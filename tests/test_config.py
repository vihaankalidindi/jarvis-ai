import json
from pathlib import Path

import httpx
import pytest

from core.config import ConfigurationError, load_settings
from server import __main__ as launcher
from server.api import create_app


def test_default_configuration_uses_local_ollama_and_disables_cloud():
    settings = load_settings(environment={})

    assert settings.port == 8765
    assert settings.data_dir == Path("data")
    assert settings.ollama_url == "http://127.0.0.1:11434"
    assert settings.fast_model == "qwen3:8b"
    assert settings.planning_model == "gpt-oss:20b"
    assert settings.allow_free_cloud is False


@pytest.mark.parametrize("name", ["qwen3:cloud", "gpt-oss:120b-cloud"])
def test_cloud_models_cannot_be_configured_as_local_routes(name):
    with pytest.raises(ConfigurationError, match="Choose a model installed locally"):
        load_settings(environment={"JARVIS_FAST_MODEL": name})


def test_toml_settings_with_environment_overrides(tmp_path):
    config = tmp_path / "jarvis.toml"
    config.write_text(
        'port = 8766\ndata_dir = "local-state"\nfast_model = "qwen3:4b"\n', encoding="utf-8"
    )
    settings = load_settings(
        environment={
            "JARVIS_CONFIG": str(config),
            "JARVIS_PORT": "8767",
            "JARVIS_OLLAMA_PORT": "11435",
        },
    )

    assert settings.port == 8767
    assert settings.data_dir == Path("local-state")
    assert settings.fast_model == "qwen3:4b"
    assert settings.ollama_url == "http://127.0.0.1:11435"


@pytest.mark.parametrize("url", ["https://jarvis.example.ts.net", "http://100.90.0.1:11434"])
def test_accepts_explicit_private_model_endpoints(url):
    assert load_settings(environment={"JARVIS_OLLAMA_URL": url}).ollama_url == url


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com",
        "http://jarvis.example.ts.net",
        "http://127.0.0.1:0",
        "http://127.0.0.1:11434/api",
        "http://127.0.0.1:11434?key=private-fixture",
        "http://host:private-fixture@127.0.0.1:11434",
    ],
)
def test_rejects_invalid_model_endpoints_without_logging_values(url):
    with pytest.raises(ConfigurationError, match="Invalid ollama_url") as error:
        load_settings(environment={"JARVIS_OLLAMA_URL": url})
    assert "private-fixture" not in str(error.value)


def test_rejects_secret_fields_and_invalid_env_ports(tmp_path):
    config = tmp_path / "jarvis.toml"
    config.write_text('api_key = "private-fixture"\n', encoding="utf-8")

    with pytest.raises(ConfigurationError, match="Unrecognized configuration option") as error:
        load_settings(config, environment={})
    assert "private-fixture" not in str(error.value)

    with pytest.raises(ConfigurationError, match="JARVIS_PORT must be a port number"):
        load_settings(environment={"JARVIS_PORT": "65536"})


def test_server_start_uses_toml_and_existing_json_settings(tmp_path, monkeypatch):
    config = tmp_path / "jarvis.toml"
    config.write_text('port = 8766\nollama_url = "http://127.0.0.1:11435"\n', encoding="utf-8")
    (tmp_path / "config.json").write_text('{"JARVIS_PORT": "8767"}', encoding="utf-8")
    monkeypatch.setattr(
        launcher.os, "environ", {"JARVIS_CONFIG": str(config), "JARVIS_DATA_DIR": str(tmp_path)}
    )
    captured = {}

    def fake_create_app(**options):
        captured["app"] = options
        return object()

    def fake_run(_app, **options):
        captured["server"] = options

    monkeypatch.setattr(launcher, "create_app", fake_create_app)
    monkeypatch.setattr(launcher.uvicorn, "run", fake_run)
    launcher.main()

    assert captured["server"]["host"] == "127.0.0.1"
    assert captured["server"]["port"] == 8767
    assert captured["app"]["ollama_url"] == "http://127.0.0.1:11435"
    assert captured["app"]["cloud_enabled"] is False


@pytest.mark.asyncio
async def test_configured_model_endpoint_passes_through_the_existing_api():
    def ollama(request):
        assert str(request.url) == "http://127.0.0.1:11435/api/chat"
        return httpx.Response(200, text='{"done":true,"message":{"content":"Hello."}}\n')

    app = create_app(
        ollama_url="http://127.0.0.1:11435", ollama_transport=httpx.MockTransport(ollama)
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1",
        ) as client,
    ):
        response = await client.post("/v1/chat", json={"prompt": "Hello"})

    assert [json.loads(line)["type"] for line in response.iter_lines()] == ["delta", "done"]
