import json
from time import time

import httpx
import pytest

from server.api import create_app
from server.control import ControlSettings, current_settings
from server.dashboard import DashboardSettings
from server.dashboard_auth import STEP, totp
from server.muse_store import BridgeStore
from server.storage import Store
from server.tools import ToolError, Toolbox

ORIGIN = "http://127.0.0.1:8765"
SECRET = b"12345678901234567890"


@pytest.fixture
def installed(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_SETUP_APP", "1")
    monkeypatch.setenv("JARVIS_MUSE_DEV", "1")
    monkeypatch.setenv("JARVIS_SUPPORT_DIR", str(tmp_path))
    monkeypatch.setenv("JARVIS_AGE_BIN", str(tmp_path / "age"))
    monkeypatch.setenv("JARVIS_AGE_KEYGEN_BIN", str(tmp_path / "age-keygen"))
    store = Store(tmp_path / "data" / "jarvis.sqlite3")
    store.path.parent.mkdir(parents=True, exist_ok=True)
    bridge = BridgeStore(store, b"\x01" * 32)
    toolbox = Toolbox(store)
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "assets").mkdir()
    (assets / "icons").mkdir()
    return (
        create_app(
            toolbox=toolbox,
            bridge=bridge,
            dashboard=DashboardSettings(assets, SECRET),
            cloud_enabled=False,
            ollama_transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]})
            ),
        ),
        bridge,
        toolbox,
    )


@pytest.mark.asyncio
async def test_muse_connection_is_scoped_approved_and_has_no_token_in_browser(installed):
    app, bridge, _ = installed
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 1234)),
            base_url=ORIGIN,
            headers={"Origin": ORIGIN},
        ) as client,
    ):
        path = "/v1/dashboard/muse/sources/enroll"
        grant = {
            "name": "muse-owner",
            "kind": "muse",
            "writes": ["note"],
            "reads": [],
            "tasks": True,
            "financial_reads": False,
            "approved": True,
        }
        assert (await client.post(path, json=grant)).status_code == 401
        login = await client.post(
            "/v1/dashboard/login",
            json={
                "code": totp(SECRET, int(time()) // STEP),
            },
        )
        assert login.is_success
        assert (await client.post(path, json=grant | {"approved": False})).status_code == 400
        assert (await client.post(path, json=grant | {"writes": ["unknown"]})).status_code == 422
        result = await client.post(path, json=grant)
        assert result.status_code == 201
        assert result.json() == {"name": "muse-owner", "credential_ready": True}
        state = (await client.get("/v1/dashboard/muse/sources")).json()
        source = next(item for item in state["sources"] if item["name"] == "muse-owner")
        assert source["writes"] == ["note"] and source["tasks"]
        old_digest = bridge.source("muse-owner").token
        edited = await client.post(
            "/v1/dashboard/muse/sources/muse-owner/permissions",
            json=grant | {"reads": ["note"], "tasks": False},
        )
        assert edited.json() == result.json()
        assert bridge.source("muse-owner").reads == frozenset({"note"})
        assert bridge.source("muse-owner").token != old_digest
        assert (
            await client.post(
                "/v1/dashboard/muse/sources/muse-owner/pause", json={"approved": True}
            )
        ).json()["status"] == "paused"
        assert (
            await client.post(
                "/v1/dashboard/muse/sources/muse-owner/resume", json={"approved": True}
            )
        ).json()["status"] == "active"
        assert (
            await client.post(
                "/v1/dashboard/muse/sources/muse-owner/rotate", json={"approved": True}
            )
        ).json() == result.json()
        assert (
            await client.post(
                "/v1/dashboard/muse/sources/muse-owner/revoke", json={"approved": True}
            )
        ).json()["status"] == "revoked"
        assert (
            await client.post(
                "/v1/dashboard/muse/sources/muse-owner/forget",
                json={"approved": True, "name": "wrong"},
            )
        ).status_code == 422
        assert (
            await client.post(
                "/v1/dashboard/muse/sources/muse-owner/forget",
                json={"approved": True, "name": "muse-owner"},
            )
        ).json()["status"] == "forgotten"
        assert all(item.name != "muse-owner" for item in bridge.sources())


@pytest.mark.asyncio
async def test_control_settings_require_auth_and_explicit_approval(installed, tmp_path):
    app, _, toolbox = installed
    path = "/v1/dashboard/control/settings"
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 1234)),
            base_url=ORIGIN,
            headers={"Origin": ORIGIN},
        ) as client,
    ):
        assert (await client.get(path)).status_code == 401
        await client.post("/v1/dashboard/login", json={"code": totp(SECRET, int(time()) // STEP)})
        initial = (await client.get(path)).json()
        assert "qwen3:8b" in initial["installed_models"]
        configured = initial["settings"] | {
            "messages": True,
            "apps": ["com.apple.Safari"],
            "disabled_tools": ["message_send", "file_read"],
        }
        assert (
            await client.post(path, json={"settings": configured, "approved": False})
        ).status_code == 400
        assert (
            await client.post(
                path, json={"settings": configured | {"apps": ["bad app"]}, "approved": True}
            )
        ).status_code == 422
        assert (await client.post(path, json={"settings": configured, "approved": True})).json()[
            "restart_required"
        ]
        saved = json.loads((tmp_path / "data" / "config.json").read_text())
        assert saved["JARVIS_MAC_APPS"] == '["com.apple.Safari"]'
        assert saved["JARVIS_MESSAGES"] == "1"
        assert current_settings(tmp_path / "data" / "config.json").disabled_tools == [
            "message_send",
            "file_read",
        ]
        assert toolbox.store.audit()[0]["tool"] == "app_settings"


def test_disabled_tool_cannot_be_invoked_or_approved(tmp_path):
    store = Store(tmp_path / "jarvis.sqlite3")
    pending = Toolbox(store).invoke("local", "timer_start", {"seconds": 1})["id"]
    toolbox = Toolbox(store, disabled=frozenset({"timer_start"}))
    assert "timer_start" not in {item["function"]["name"] for item in toolbox.definitions()}
    assert (
        toolbox.invoke("local", "timer_start", {"seconds": 1})["text"]
        == "That tool is unavailable."
    )
    with pytest.raises(ToolError, match="no longer configured"):
        toolbox.decide("local", pending, True)


def test_tailnet_and_model_settings_reject_unsafe_values():
    with pytest.raises(ValueError):
        ControlSettings(
            tailnet_enabled=True,
            tailnet_host="example.com",
            tailnet_login="owner",
            tailnet_devices=["8.8.8.8"],
        )
    with pytest.raises(ValueError):
        ControlSettings(code_model="paid-cloud:model")
