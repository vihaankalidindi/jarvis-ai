"""Measure a local Ollama model without calling a cloud endpoint."""

import argparse
import ipaddress
import json
from time import monotonic
from urllib.parse import urlsplit

import httpx


def loopback_url(value: str) -> str:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "http"
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise ValueError("Use a local HTTP Ollama address such as http://127.0.0.1:11434.")
    try:
        address = ipaddress.ip_address(parsed.hostname or "")
    except ValueError:
        if parsed.hostname != "localhost":
            raise ValueError("The benchmark accepts only a loopback Ollama address.") from None
    else:
        if not address.is_loopback:
            raise ValueError("The benchmark accepts only a loopback Ollama address.")
    return value.rstrip("/")


def measure(
    endpoint: str, model: str, client: httpx.Client | None = None
) -> dict[str, float | str]:
    endpoint = loopback_url(endpoint)
    own = client is None
    client = client or httpx.Client(base_url=endpoint, timeout=180, trust_env=False)
    try:
        tags = client.get("/api/tags")
        tags.raise_for_status()
        names = {item["name"] for item in tags.json().get("models", [])}
        if model not in names:
            raise ValueError(
                f"Model {model} is not installed locally. Pull it before benchmarking."
            )
        started = monotonic()
        reply = client.post(
            "/api/generate",
            json={
                "model": model,
                "prompt": "In one short sentence, explain why a test restore matters.",
                "stream": False,
                "options": {"num_ctx": 4096, "num_predict": 80},
            },
        )
        reply.raise_for_status()
        data = reply.json()
        elapsed = monotonic() - started
        count = int(data.get("eval_count") or 0)
        seconds = int(data.get("eval_duration") or 0) / 1_000_000_000
        return {
            "model": model,
            "wall_seconds": round(elapsed, 2),
            "generated_tokens": count,
            "tokens_per_second": round(count / seconds, 2) if seconds else 0.0,
        }
    finally:
        if own:
            client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ollama", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen3:8b")
    args = parser.parse_args()
    print(json.dumps(measure(loopback_url(args.ollama), args.model), indent=2))


if __name__ == "__main__":
    main()
