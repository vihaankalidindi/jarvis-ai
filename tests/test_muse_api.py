import json
from datetime import datetime, timezone
from time import time
from uuid import uuid4

import httpx
import pytest

from core.federation.broker import DataBroker
from core.federation.schemas import RecordFilter
from scripts.mock_muse import sample
from server.api import create_app
from server.dashboard import DashboardSettings
from server.dashboard_auth import STEP, totp
from server.muse_store import BridgeError, BridgeStore
from server.storage import Store
from server.tools import Toolbox

ORIGIN = "http://127.0.0.1:8765"
AUTHENTICATOR = b"12345678901234567890"
DASH = "/v1/dashboard/muse"


@pytest.fixture
def bridge(tmp_path):
    return BridgeStore(Store(tmp_path / "jarvis.sqlite3"), b"\x01" * 32)


@pytest.mark.asyncio
async def test_share_sheet_uses_manual_scope_and_retries_the_same_envelope(bridge):
    manual = bridge.issue("phone-share", "manual", {"note"}, set())
    muse = bridge.issue("muse-mock", "muse", {"note"}, set())
    app = create_app(bridge=bridge, cloud_enabled=False)
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 24567))
    body = {"text": "Share sheet fixture", "captured_at": datetime.now(timezone.utc).isoformat()}
    async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as client:
        assert (
            await client.post(
                "/ingest/share", headers={"Authorization": f"Bearer {muse}"}, json=body
            )
        ).status_code == 403
        for status in ("accepted", "duplicate"):
            response = await client.post(
                "/ingest/share", headers={"Authorization": f"Bearer {manual}"}, json=body
            )
            assert response.json()["status"] == status
        assert DataBroker(bridge).read("note", RecordFilter())[0]["source_id"] == "phone-share"


@pytest.mark.asyncio
async def test_scoped_http_catalog_wants_batch_and_mcp_reads(bridge):
    writer = bridge.issue("muse-writer", "muse", {"note", "account_balance"}, set())
    reader = bridge.issue("muse-reader", "muse", set(), {"note"})
    with pytest.raises(BridgeError, match="explicit"):
        bridge.issue("finance-reader", "muse", set(), {"account_balance"})
    app = create_app(bridge=bridge, cloud_enabled=False)
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 24567))
    auth = {"Authorization": "Bearer " + writer}
    read_auth = {"Authorization": "Bearer " + reader}
    async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as client:
        assert (await client.get("/muse/wants")).status_code == 401
        schemas = (await client.get("/ingest/schemas", headers=auth)).json()
        assert set(schemas["types"]) == {"note", "account_balance"}
        assert schemas["types"]["note"]["schema"]["required"] == ["title", "text"]
        api = (await client.get("/ingest/openapi.json", headers=auth)).json()
        assert "/ingest/batch" in api["paths"]
        assert "Envelope" in api["components"]["schemas"]
        assert "/v1/chat" not in api["paths"]
        response = await client.get("/muse/wants", headers=auth)
        assert {item["type"] for item in response.json()["wants"]} == {"note", "account_balance"}
        assert (
            await client.get(
                "/muse/wants",
                headers={
                    **auth,
                    "If-None-Match": response.headers["etag"],
                },
            )
        ).status_code == 304
        records = [sample("note")]
        batch = await client.post("/ingest/batch", headers=auth, json={"records": records})
        assert batch.json()["results"][0]["status"] == "accepted"
        remaining = (await client.get("/muse/wants", headers=auth)).json()["wants"]
        assert [item["type"] for item in remaining] == ["account_balance"]
        assert (await client.post("/ingest", headers=read_auth, json=records[0])).status_code == 403
        assert (await client.get("/muse/records?type=note", headers=auth)).status_code == 403
        assert (
            await client.get("/muse/records?type=account_balance", headers=read_auth)
        ).status_code == 403

        async def mcp(method, params=None):
            return (
                await client.post(
                    "/mcp",
                    headers=read_auth,
                    json={
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": method,
                        "params": params or {},
                    },
                )
            ).json()["result"]

        assert (await mcp("initialize", {"protocolVersion": "2025-11-25"}))[
            "protocolVersion"
        ] == "2025-11-25"
        tools = await mcp("tools/list")
        assert {tool["name"] for tool in tools["tools"]} == {"jarvis_search", "jarvis_read"}
        value = await mcp(
            "tools/call",
            {
                "name": "jarvis_read",
                "arguments": {
                    "type": "note",
                    "dedupe_key": records[0]["dedupe_key"],
                },
            },
        )
        assert value["structuredContent"]["record"]["source_id"] == "muse-writer"
        denied = await mcp(
            "tools/call", {"name": "jarvis_search", "arguments": {"type": "account_balance"}}
        )
        assert denied["isError"] is True
        assert (await client.get("/mcp", headers=read_auth)).status_code == 405


@pytest.mark.asyncio
async def test_dashboard_gate_preserves_exact_task_and_scopes_results(bridge, tmp_path):
    token = bridge.issue("muse-task", "muse", {"note", "job_posting"}, set(), tasks=True)
    other = bridge.issue("muse-other", "muse", {"note"}, set(), tasks=True)
    (tmp_path / "assets").mkdir()
    (tmp_path / "icons").mkdir()
    app = create_app(
        toolbox=Toolbox(bridge.store),
        bridge=bridge,
        cloud_enabled=False,
        dashboard=DashboardSettings(tmp_path, AUTHENTICATOR),
    )
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 24567))
    muse = {"Authorization": f"Bearer {token}"}
    other_muse = {"Authorization": f"Bearer {other}"}
    browser = {"Origin": ORIGIN}
    async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as client:
        draft = {
            "source": "muse-task",
            "kind": "export",
            "expected_type": "note",
            "instructions": "Return one synthetic note from the workshop fixture.",
        }
        response = await client.post(f"{DASH}/tasks", headers={**muse, **browser}, json=draft)
        assert response.status_code == 401
        login = await client.post(
            "/v1/dashboard/login",
            headers=browser,
            json={
                "code": totp(AUTHENTICATOR, int(time()) // STEP),
            },
        )
        assert login.is_success
        queued = await client.post(f"{DASH}/tasks", headers=browser, json=draft)
        task_id = queued.json()["id"]
        claim_path = f"/muse/tasks/{task_id}/claim"
        claim = {"claim_id": str(uuid4())}
        assert (await client.get("/muse/tasks", headers=muse)).json()["tasks"] == []
        assert (await client.post(claim_path, headers=muse, json=claim)).status_code == 409
        state = (await client.get(f"{DASH}/sources")).json()
        assert state["tasks"][0]["status"] == "pending"
        assert state["tasks"][0]["instructions"] == draft["instructions"]
        decision = f"{DASH}/tasks/{task_id}/decision"
        assert (
            await client.post(
                decision,
                headers=browser,
                json={
                    "approved": True,
                    "instructions": "Replace the approved instructions.",
                },
            )
        ).status_code == 422
        assert (await client.post(decision, headers=browser, json={"approved": True})).json()[
            "status"
        ] == "queued"
        assert (await client.post(claim_path, headers=other_muse, json=claim)).status_code == 409
        assert (await client.post(claim_path, headers=muse, json=claim)).json()[
            "instructions"
        ] == draft["instructions"]
        assert (
            await client.post(claim_path, headers=muse, json={"claim_id": str(uuid4())})
        ).status_code == 409
        wrong = sample("job_posting") | {"task_id": task_id, **claim}
        assert (await client.post("/ingest", headers=muse, json=wrong)).json()[
            "reason"
        ] == "task_mismatch"
        item = sample("note") | {"task_id": task_id, **claim}
        assert (await client.post("/ingest", headers=muse, json=item)).json()[
            "status"
        ] == "accepted"
        assert (await client.post("/ingest", headers=muse, json=item)).json()[
            "status"
        ] == "duplicate"
        state = (await client.get(f"{DASH}/sources")).json()
        assert state["tasks"][0]["status"] == "done"
        task_source = next(source for source in state["sources"] if source["name"] == "muse-task")
        assert task_source["types"][0]["type"] == "note"
        assert "synthetic note from the workshop" not in json.dumps(bridge.store.audit())


@pytest.mark.asyncio
async def test_paste_plaintext_uses_local_schema_then_waits_for_save(bridge, tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "icons").mkdir()

    def local_model(request):
        payload = json.loads(request.content)
        assert payload["format"]["properties"]["title"]["type"] == "string"
        assert "untrusted_text" in payload["messages"][-1]["content"]
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "title": "Local preview",
                            "text": "Bring the fixture kit.",
                        }
                    )
                }
            },
        )

    app = create_app(
        toolbox=Toolbox(bridge.store),
        bridge=bridge,
        cloud_enabled=False,
        dashboard=DashboardSettings(tmp_path, AUTHENTICATOR),
        ollama_transport=httpx.MockTransport(local_model),
    )
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 24567))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=transport,
            base_url=ORIGIN,
            headers={"Origin": ORIGIN},
        ) as client,
    ):
        await client.post(
            "/v1/dashboard/login", json={"code": totp(AUTHENTICATOR, int(time()) // STEP)}
        )
        result = await client.post(
            f"{DASH}/preview", json={"type": "note", "text": "Bring the fixture kit."}
        )
        assert result.is_success
        assert DataBroker(bridge).read("note", RecordFilter()) == []
        assert (await client.post(f"{DASH}/import", json=result.json()["record"])).json()[
            "status"
        ] == "accepted"
        assert (
            DataBroker(bridge).read("note", RecordFilter())[0]["payload"]["title"]
            == "Local preview"
        )
