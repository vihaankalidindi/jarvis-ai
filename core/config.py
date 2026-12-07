"""Validate non-secret Jarvis settings with explicit environment overrides."""

import argparse
import ipaddress
import os
import re
import tomllib
from collections.abc import Mapping
from datetime import time, timezone, tzinfo
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    ValidationError,
    field_validator,
)

TAILNET_IPV4 = ipaddress.ip_network("100.64.0.0/10")
TAILNET_IPV6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")
MODEL_NAME = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.:/-]{0,127}$")]


class ConfigurationError(ValueError):
    """A settings error suitable for display without disclosing input values."""


class BriefingSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    timezone: str = "UTC"
    daily_time: str | None = None
    weekly_time: str | None = None
    topics: tuple[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)], ...
    ] = Field(
        default=("cybersecurity", "risk", "regulation", "job market"),
        max_length=12,
    )

    @field_validator("timezone")
    @classmethod
    def zone(cls, value: str) -> str:
        try:
            if value != "UTC":
                ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValueError("Use an IANA timezone such as America/Chicago.") from None
        return value

    @field_validator("daily_time", "weekly_time")
    @classmethod
    def wall_time(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
            raise ValueError("Use a time in 24-hour HH:MM format.")
        return value

    def due(self, configured: str | None, local: time) -> bool:
        return configured is not None and local >= time.fromisoformat(configured)

    @property
    def zone_info(self) -> tzinfo:
        return timezone.utc if self.timezone == "UTC" else ZoneInfo(self.timezone)


def parse_port(value: str, variable: str) -> int:
    if (
        not value.isascii()
        or not value.isdecimal()
        or len(value) > 5
        or not 1 <= int(value) <= 65535
    ):
        raise ConfigurationError(f"{variable} must be a port number between 1 and 65535.")
    return int(value)


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    port: Annotated[int, Field(strict=True, ge=1, le=65535)] = 8765
    data_dir: Path = Path("data")
    ollama_url: str = "http://127.0.0.1:11434"
    fast_model: MODEL_NAME = "qwen3:8b"
    planning_model: MODEL_NAME = "gpt-oss:20b"
    code_model: MODEL_NAME = "devstral:24b"
    vision_model: MODEL_NAME = "qwen2.5vl:7b"
    allow_free_cloud: StrictBool = False
    briefing: BriefingSettings = Field(default_factory=BriefingSettings)

    @field_validator("data_dir", mode="before")
    @classmethod
    def expand_data_dir(cls, value: object) -> object:
        if isinstance(value, (str, Path)):
            if isinstance(value, str) and not value.strip():
                raise ValueError("Choose a local data directory.")
            try:
                return Path(value).expanduser()
            except RuntimeError as exc:
                raise ValueError("The data directory could not be resolved.") from exc
        return value

    @field_validator("ollama_url")
    @classmethod
    def private_ollama_endpoint(cls, value: str) -> str:
        error = "Use a loopback URL, a Tailscale IP, or an HTTPS .ts.net URL for Ollama."
        if any(character.isspace() or ord(character) < 32 for character in value):
            raise ValueError(error)
        try:
            url = urlsplit(value)
            host = url.hostname
            port = url.port
        except ValueError as exc:
            raise ValueError(error) from exc
        if (
            url.scheme not in ("http", "https")
            or not host
            or url.username is not None
            or url.path not in ("", "/")
            or url.query
            or url.fragment
            or port == 0
        ):
            raise ValueError(error)

        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            private = host == "localhost" or (host.endswith(".ts.net") and url.scheme == "https")
        else:
            private = address.is_loopback or address in TAILNET_IPV4 or address in TAILNET_IPV6
        if not private:
            raise ValueError(error)
        return f"{url.scheme}://{url.netloc}"

    @field_validator("fast_model", "planning_model", "code_model", "vision_model")
    @classmethod
    def local_model_name(cls, value: str) -> str:
        if value.casefold().endswith((":cloud", "-cloud")):
            raise ValueError("Choose a model installed locally in Ollama.")
        return value

    def with_environment(self, environment: Mapping[str, str]) -> "Settings":
        values = self.model_dump()
        overrides = {
            "JARVIS_DATA_DIR": "data_dir",
            "JARVIS_FAST_MODEL": "fast_model",
            "JARVIS_PLANNING_MODEL": "planning_model",
            "JARVIS_CODE_MODEL": "code_model",
            "JARVIS_VISION_MODEL": "vision_model",
        }
        for variable, field in overrides.items():
            if variable in environment:
                values[field] = environment[variable]
        if "JARVIS_PORT" in environment:
            values["port"] = parse_port(environment["JARVIS_PORT"], "JARVIS_PORT")
        if "JARVIS_OLLAMA_URL" in environment:
            values["ollama_url"] = environment["JARVIS_OLLAMA_URL"]
        elif "JARVIS_OLLAMA_PORT" in environment:
            port = parse_port(environment["JARVIS_OLLAMA_PORT"], "JARVIS_OLLAMA_PORT")
            values["ollama_url"] = f"http://127.0.0.1:{port}"
        if "JARVIS_ALLOW_FREE_CLOUD" in environment:
            enabled = environment["JARVIS_ALLOW_FREE_CLOUD"]
            if enabled not in ("0", "1"):
                raise ConfigurationError("JARVIS_ALLOW_FREE_CLOUD must be 0 or 1.")
            values["allow_free_cloud"] = enabled == "1"
        return validate_settings(values)


def validate_settings(values: dict[str, object]) -> Settings:
    try:
        return Settings.model_validate(values)
    except ValidationError as exc:
        problems = []
        for error in exc.errors(include_input=False, include_context=False, include_url=False):
            if error["type"] == "extra_forbidden":
                problems.append(
                    "Unrecognized configuration option. Use the keys in the example file."
                )
            else:
                field = ".".join(str(part) for part in error["loc"])
                problems.append(f"Invalid {field}. {error['msg']}")
        raise ConfigurationError(" ".join(dict.fromkeys(problems))) from None


def config_path(environment: Mapping[str, str]) -> Path | None:
    value = environment.get("JARVIS_CONFIG")
    if value is None:
        return None
    if not value.strip():
        raise ConfigurationError("JARVIS_CONFIG must point to a TOML file.")
    return Path(value)


def read_settings(path: Path | None = None) -> Settings:
    if path is None:
        return Settings()
    try:
        with path.expanduser().open("rb") as file:
            values = tomllib.load(file)
    except (OSError, RuntimeError, tomllib.TOMLDecodeError, UnicodeError):
        raise ConfigurationError("Could not read the selected TOML settings file.") from None
    return validate_settings(values)


def load_settings(
    path: Path | None = None, *, environment: Mapping[str, str] | None = None
) -> Settings:
    env = os.environ if environment is None else environment
    return read_settings(path if path is not None else config_path(env)).with_environment(env)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate Jarvis settings without starting a service."
    )
    parser.add_argument(
        "--config", type=Path, help="TOML settings file. Defaults to JARVIS_CONFIG when set."
    )
    args = parser.parse_args()
    try:
        load_settings(args.config)
    except ConfigurationError as exc:
        parser.exit(2, f"Jarvis configuration error. {exc}\n")
    print("Jarvis configuration is valid.")


if __name__ == "__main__":
    main()
