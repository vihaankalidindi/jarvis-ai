from pathlib import Path
from time import time
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from server.access import Tailnet
from server.api import create_app
from server.dashboard import DashboardSettings, local_ntfy_url, publish_due
from server.dashboard_auth import STEP, totp
from server.dashboard_store import DashboardStore
from server.storage import Store
from server.tools import Toolbox

SECRET = b"12345678901234567890"
HOST = "jarvis.example.ts.net"
OWNER = "100.90.0.1"
SECOND = "100.90.0.2"
ORIGIN = f"https://{HOST}"
FORWARDED = {
    "x-forwarded-host": HOST,
    "x-forwarded-proto": "https",
    "x-forwarded-for": OWNER,
    "tailscale-user-login": "owner@example.invalid",
}
PREFIX = "/v1/dashboard"


@pytest.fixture
def service(tmp_path: Path):
    public = tmp_path / "public"
    (public / "assets").mkdir(parents=True)
    (public / "icons").mkdir()
    (public / "index.html").write_text("<title>Jarvis</title>", encoding="utf-8")
    store = Store(tmp_path / "jarvis.sqlite3")
    tailnet = Tailnet(HOST, FORWARDED["tailscale-user-login"], frozenset({OWNER, SECOND}))
    app = create_app(
        toolbox=Toolbox(store),
        tailnet=tailnet,
        dashboard=DashboardSettings(public, SECRET),
        ollama_transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                text='{"message":{"content":"A local answer."},"done":true}\n',
            )
        ),
        cloud_enabled=False,
    )
    return app, DashboardStore(store)


def code():
    return totp(SECRET, int(time()) // STEP)


def test_totp_known_vector():
    assert totp(SECRET, 59 // STEP) == "287082"


def test_dashboard_auth_protects_tailnet_data_and_binds_the_cookie(service):
    app, database = service
    with TestClient(app, base_url=ORIGIN, headers=FORWARDED, client=("127.0.0.1", 40000)) as client:
        shell = client.get("/")
        assert shell.status_code == 200
        assert shell.headers["cache-control"] == "no-store"
        assert "frame-ancestors 'none'" in shell.headers["content-security-policy"]
        assert client.get(f"{PREFIX}/state").status_code == 401
        assert client.get("/v1/history").status_code == 401
        assert (
            client.get("/v1/alarms", headers={"x-forwarded-for": "100.90.0.99"}).status_code == 403
        )
        payload = {"code": code()}
        assert client.post(f"{PREFIX}/login", json=payload).status_code == 403
        assert (
            client.post(
                f"{PREFIX}/login", json=payload, headers={"origin": "https://other.invalid"}
            ).status_code
            == 403
        )
        result = client.post(f"{PREFIX}/login", json=payload, headers={"origin": ORIGIN})
        assert result.status_code == 200
        cookie = result.headers["set-cookie"].lower()
        assert all(attribute in cookie for attribute in ("secure", "httponly", "samesite=strict"))
        assert (
            client.post(f"{PREFIX}/login", json=payload, headers={"origin": ORIGIN}).status_code
            == 401
        )
        assert client.get(f"{PREFIX}/state").status_code == 200
        assert client.get(f"{PREFIX}/state", headers={"x-forwarded-for": SECOND}).status_code == 401
        assert database.revoke_sessions(OWNER) == 1
        assert client.get("/v1/history").status_code == 401


def test_dashboard_rate_limits_bad_authenticator_codes(service):
    app, _ = service
    current = int(time()) // STEP
    accepted = {totp(SECRET, current + offset) for offset in (-2, -1, 0, 1, 2)}
    wrong = next(f"{value:06d}" for value in range(20) if f"{value:06d}" not in accepted)
    with TestClient(
        app, base_url=ORIGIN, headers={**FORWARDED, "origin": ORIGIN}, client=("127.0.0.1", 40000)
    ) as client:
        for _ in range(5):
            assert client.post(f"{PREFIX}/login", json={"code": wrong}).status_code == 401
        assert client.post(f"{PREFIX}/login", json={"code": code()}).status_code == 429


def test_capture_token_is_scoped_and_retry_safe(service):
    app, database = service
    token = database.issue_capture_token(OWNER)
    headers = {**FORWARDED, "Authorization": f"Bearer {token}"}
    body = {"text": "Remember to charge the laptop.", "request_id": str(uuid4())}
    with TestClient(app, base_url=ORIGIN, headers=headers, client=("127.0.0.1", 40000)) as client:
        assert client.get(f"{PREFIX}/state").status_code == 401
        path = f"{PREFIX}/capture"
        assert client.post(path, json=body, headers={"x-forwarded-for": SECOND}).status_code == 401
        saved = client.post(path, json=body)
        assert saved.status_code == 201
        assert client.post(path, json=body).json() == saved.json()
        assert client.post(path, json={**body, "text": "Other note"}).status_code == 409
        assert [capture["body"] for capture in database.recent_captures()] == [body["text"]]
        assert database.store.audit()[0]["permission"] == "DRAFT"
        assert "charge the laptop" not in str(database.store.audit())
        database.revoke_capture_tokens(OWNER)
        assert client.post(path, json=body).status_code == 401


def test_dashboard_chat_requires_an_origin_and_session(service):
    app, _ = service
    origin = "http://127.0.0.1:8765"
    chat = f"ws://127.0.0.1:8765{PREFIX}/chat"
    with TestClient(app, base_url=origin, client=("127.0.0.1", 40000)) as client:
        assert client.get("/v1/history").status_code == 200
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(chat, headers={"origin": origin}),
        ):
            pytest.fail("Unauthenticated browser socket opened")
        assert client.post(
            f"{PREFIX}/login", json={"code": code()}, headers={"origin": origin}
        ).is_success
        with pytest.raises(WebSocketDisconnect), client.websocket_connect(chat):
            pytest.fail("Browser socket without an origin opened")
        with client.websocket_connect(chat, headers={"origin": origin}) as socket:
            socket.send_json({"prompt": "Hello"})
            assert socket.receive_json() == {"type": "delta", "text": "A local answer."}
            assert socket.receive_json()["type"] == "done"
        client.post(f"{PREFIX}/logout", headers={"origin": origin}, json={})
        assert client.get(f"{PREFIX}/state").status_code == 401


@pytest.mark.parametrize(
    "url",
    [
        "https://ntfy.sh/jarvis",
        "https://192.0.2.1/jarvis",
        "http://127.0.0.1/",
        "http://someone@127.0.0.1/jarvis",
        "http://127.0.0.1/jarvis?token=value",
    ],
)
def test_ntfy_requires_a_private_destination(url):
    with pytest.raises(ValueError, match="ntfy"):
        local_ntfy_url(url)


@pytest.mark.asyncio
async def test_ntfy_retries_then_records_delivery_without_sending_reminder_text(service):
    _, database = service
    with database.store.connect() as db:
        db.execute(
            "INSERT INTO alarms (due,title,kind) VALUES (?,?,?)",
            (time() - 2, "Private task", "reminder"),
        )
    address = local_ntfy_url("http://127.0.0.1:2586/jarvis")
    attempts = []

    def upstream(request):
        assert str(request.url) == address
        assert b"Private task" not in request.content
        attempts.append(request.content)
        return httpx.Response(503 if len(attempts) == 1 else 200)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(upstream), trust_env=False
    ) as client:
        for _ in range(3):
            await publish_due(database, client, address)
    assert len(attempts) == 2
    assert database.pending_ntfy(time()) == []
