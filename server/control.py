"""Authenticated, Mac-local controls for an installed Jarvis app."""

import ipaddress
import json
import os
import subprocess
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator

from .access import TAILNET_IPV4, TAILNET_IPV6
from .mac_actions import BUNDLE
from .tools import Toolbox

PREFIX = "/v1/dashboard/control"
MODELS = (
    "qwen3:8b",
    "gpt-oss:20b",
    "devstral:24b",
    "qwen2.5-coder:7b",
    "qwen2.5vl:7b",
    "nomic-embed-text",
)
MANAGED_TOOLS = frozenset(
    {
        "calendar_list",
        "calendar_create",
        "calendar_update",
        "reminder_create",
        "timer_start",
        "notes_create",
        "notes_list",
        "files_list",
        "file_read",
        "message_send",
        "app_open",
        "shortcut_run",
        "home_control",
        "memory_change",
        "imported_records",
    }
)


class ControlSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: StrictBool = False
    apps: list[str] = Field(default_factory=list, max_length=30)
    shortcuts: list[str] = Field(default_factory=list, max_length=30)
    home: list[str] = Field(default_factory=list, max_length=30)
    disabled_tools: list[str] = Field(default_factory=list)
    fast_model: str = "qwen3:8b"
    planning_model: str = "gpt-oss:20b"
    code_model: str = "devstral:24b"
    vision_model: str = "qwen2.5vl:7b"
    tailnet_enabled: StrictBool = False
    tailnet_host: Annotated[str, StringConstraints(max_length=253)] = ""
    tailnet_login: Annotated[str, StringConstraints(max_length=254)] = ""
    tailnet_devices: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def valid_connections(self) -> "ControlSettings":
        if any(not BUNDLE.fullmatch(value) for value in self.apps):
            raise ValueError("Choose Mac app bundle IDs such as com.apple.Safari.")
        if any(
            not value.strip() or len(value) > 200 or any(ord(char) < 32 for char in value)
            for value in self.shortcuts + self.home
        ):
            raise ValueError("Choose valid local Shortcut names.")
        if set(self.disabled_tools) - MANAGED_TOOLS:
            raise ValueError("Choose only Jarvis tools shown in settings.")
        if any(
            model not in MODELS
            for model in (self.fast_model, self.planning_model, self.code_model, self.vision_model)
        ):
            raise ValueError("Choose a supported free local model.")
        if self.tailnet_enabled:
            if (
                not self.tailnet_host.endswith(".ts.net")
                or not self.tailnet_login
                or not self.tailnet_devices
            ):
                raise ValueError("Enter the Tailscale host, login, and allowed device addresses.")
            for value in self.tailnet_devices:
                try:
                    address = ipaddress.ip_address(value)
                except ValueError:
                    raise ValueError("Use Tailscale device IP addresses.") from None
                if address not in TAILNET_IPV4 and address not in TAILNET_IPV6:
                    raise ValueError("Use Tailscale device IP addresses.")
        return self


class SaveSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    settings: ControlSettings
    approved: StrictBool


class PullModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str
    approved: StrictBool


def local_package(request: Request, approved: bool = True) -> None:
    if request.state.owner != "local" or os.environ.get("JARVIS_SETUP_APP") != "1":
        raise HTTPException(403, "Manage these settings in Jarvis on the Mac.")
    if not approved:
        raise HTTPException(400, "Confirm this change in the app first.")


def config_file(toolbox: Toolbox) -> Path:
    return toolbox.store.path.parent / "config.json"


def read_config(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Jarvis settings must be an object.")
    return value


def decode_list(value: object) -> list[str]:
    try:
        decoded = json.loads(value) if isinstance(value, str) else value
    except ValueError:
        return []
    return decoded if isinstance(decoded, list) else []


def current_settings(path: Path) -> ControlSettings:
    raw = read_config(path)
    return ControlSettings(
        messages=raw.get("JARVIS_MESSAGES") == "1",
        apps=decode_list(raw.get("JARVIS_MAC_APPS", "[]")),
        shortcuts=decode_list(raw.get("JARVIS_SHORTCUTS", "[]")),
        home=decode_list(raw.get("JARVIS_HOME_SHORTCUTS", "[]")),
        disabled_tools=decode_list(raw.get("JARVIS_DISABLED_TOOLS", "[]")),
        fast_model=raw.get("JARVIS_FAST_MODEL", "qwen3:8b"),
        planning_model=raw.get("JARVIS_PLANNING_MODEL", "gpt-oss:20b"),
        code_model=raw.get("JARVIS_CODE_MODEL", "devstral:24b"),
        vision_model=raw.get("JARVIS_VISION_MODEL", "qwen2.5vl:7b"),
        tailnet_enabled=raw.get("JARVIS_TAILNET_ENABLED") == "1",
        tailnet_host=raw.get("JARVIS_TAILNET_HOST", ""),
        tailnet_login=raw.get("JARVIS_TAILNET_LOGIN", ""),
        tailnet_devices=decode_list(raw.get("JARVIS_TAILNET_DEVICES_JSON", "[]")),
    )


def save_settings(path: Path, settings: ControlSettings) -> None:
    from core import audit
    from core.permissions import Permission
    from .storage import Store

    raw = read_config(path)
    raw.update(
        {
            "JARVIS_MESSAGES": "1" if settings.messages else "0",
            "JARVIS_MAC_APPS": json.dumps(settings.apps),
            "JARVIS_SHORTCUTS": json.dumps(settings.shortcuts),
            "JARVIS_HOME_SHORTCUTS": json.dumps(settings.home),
            "JARVIS_DISABLED_TOOLS": json.dumps(settings.disabled_tools),
            "JARVIS_FAST_MODEL": settings.fast_model,
            "JARVIS_PLANNING_MODEL": settings.planning_model,
            "JARVIS_CODE_MODEL": settings.code_model,
            "JARVIS_VISION_MODEL": settings.vision_model,
            "JARVIS_TAILNET_ENABLED": "1" if settings.tailnet_enabled else "0",
            "JARVIS_TAILNET_HOST": settings.tailnet_host,
            "JARVIS_TAILNET_LOGIN": settings.tailnet_login,
            "JARVIS_TAILNET_DEVICES": ",".join(settings.tailnet_devices),
            "JARVIS_TAILNET_DEVICES_JSON": json.dumps(settings.tailnet_devices),
        }
    )
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    draft = path.with_suffix(".tmp")
    with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
        json.dump(raw, file, sort_keys=True)
        file.write("\n")
    draft.replace(path)
    with Store(path.parent / "jarvis.sqlite3").connect() as db:
        audit.append(
            db,
            "local",
            "app_settings",
            "updated",
            "Connection and tool permissions updated",
            Permission.ACT,
        )


def available_shortcuts() -> list[str]:
    if not Path("/usr/bin/shortcuts").is_file():
        return []
    try:
        result = subprocess.run(
            ["/usr/bin/shortcuts", "list"], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return (
        [value.strip() for value in result.stdout.splitlines() if value.strip()][:100]
        if result.returncode == 0
        else []
    )


def install_control(app: FastAPI, toolbox: Toolbox) -> None:
    @app.get(f"{PREFIX}/settings")
    async def settings(request: Request) -> dict:
        local_package(request)
        configured = current_settings(config_file(toolbox))
        try:
            reply = await request.app.state.ollama.get("/api/tags", timeout=4)
            reply.raise_for_status()
            installed = [item.get("name") for item in reply.json().get("models", [])]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            installed = []
        return {
            "settings": configured.model_dump(),
            "installed_models": installed,
            "available_models": MODELS,
            "tools": sorted(MANAGED_TOOLS),
            "knowledge_folder": os.environ.get("JARVIS_FILE_ROOTS", ""),
            "inbox": os.environ.get("JARVIS_MUSE_INBOX", ""),
            "tailnet_status": (
                (Path(os.environ.get("JARVIS_SESSION_DIR", "")) / "tailnet-status")
                .read_text(encoding="utf-8")
                .strip()
                if os.environ.get("JARVIS_SESSION_DIR")
                and (Path(os.environ["JARVIS_SESSION_DIR"]) / "tailnet-status").is_file()
                else "Off"
            ),
            "available_shortcuts": available_shortcuts(),
        }

    @app.post(f"{PREFIX}/settings")
    def update(value: SaveSettings, request: Request) -> dict:
        local_package(request, value.approved)
        save_settings(config_file(toolbox), value.settings)
        return {"status": "saved", "restart_required": True}

    @app.post(f"{PREFIX}/models/pull")
    async def pull(value: PullModel, request: Request) -> dict:
        local_package(request, value.approved)
        if value.model not in MODELS:
            raise HTTPException(422, "Choose one of the listed local models.")
        try:
            reply = await request.app.state.ollama.post(
                "/api/pull", json={"model": value.model, "stream": False}, timeout=1800
            )
            reply.raise_for_status()
        except httpx.HTTPError as exc:
            raise HTTPException(503, "Ollama could not download this free local model.") from exc
        toolbox.store.record(request.state.owner, "model_pull", "completed", value.model)
        return {"status": "installed", "model": value.model}
