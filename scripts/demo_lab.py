"""Exercise Income Lab and Intelligence using only disposable sample records."""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from uuid import uuid4

import httpx

from core.income import INCOME_TYPES
from core.intelligence import INTELLIGENCE_TYPES
from scripts.mock_muse import LAB_PROJECT, LAB_SUBJECT, lab_records, sync_records
from server.api import create_app
from server.dashboard import DashboardSettings
from server.dashboard_auth import STEP, totp
from server.muse_store import BridgeStore
from server.storage import Store
from server.tools import Toolbox

ORIGIN = "http://127.0.0.1:8765"
DASH = "/v1/dashboard"
API = DASH + "/lab"
SECRET = b"01234567890123456789"


async def exercise(directory: Path, mock_muse: bool) -> None:
    (directory / "assets").mkdir(parents=True)
    (directory / "icons").mkdir()
    store = Store(directory / "jarvis.sqlite3")
    bridge = BridgeStore(store, b"\x31" * 32)
    app = create_app(
        toolbox=Toolbox(store),
        bridge=bridge,
        dashboard=DashboardSettings(directory, SECRET),
        cloud_enabled=False,
    )
    now = datetime.now(timezone.utc)
    records = lab_records(now)
    transport = httpx.ASGITransport(app=app)
    mode = "Mock Muse" if mock_muse else "Local entry"
    token = (
        bridge.issue(
            "muse-lab-demo", "muse", set(INCOME_TYPES) | set(INTELLIGENCE_TYPES), set(), tasks=True
        )
        if mock_muse
        else ""
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}
        ) as owner,
        httpx.AsyncClient(
            transport=transport,
            base_url=ORIGIN,
            headers={"Authorization": f"Bearer {token}"} if token else {},
        ) as muse,
    ):
        (
            await owner.post(DASH + "/login", json={"code": totp(SECRET, int(time()) // STEP)})
        ).raise_for_status()

        async def post(path: str, value: dict) -> dict:
            return (await owner.post(API + path, json=value)).raise_for_status().json()

        async def draft(path: str, value: dict) -> str:
            identifier = str(uuid4())
            assert (await post(path, {"id": identifier, "value": value}))["revision"] == 1
            return identifier

        if mock_muse:
            assert await sync_records(muse, records) == len(records)
            ideas = (await owner.get(API + "/income")).raise_for_status().json()["ideas"]
            assert ideas[0]["payload"]["title"] == LAB_PROJECT

        project = await draft(
            "/income/projects",
            {
                "title": LAB_PROJECT,
                "summary": "Offer one small-business vendor risk review.",
                "stage": "testing",
                "reserve": "600",
                "scores": {
                    "market": 4,
                    "advantage": 5,
                    "speed": 4,
                    "cost": 5,
                    "risk": 4,
                    "career": 5,
                },
            },
        )
        path = "/income/projects/" + project
        await draft(
            path + "/experiments",
            {
                "title": "Ask about a pilot",
                "hypothesis": "Owners need a short review they can reuse.",
                "cheapest_test": "Interview one owner using a sample checklist.",
                "metric": "One request for a follow-up.",
                "cost_limit": "10",
                "time_limit_hours": "2",
                "result": "One owner asked for a shorter checklist.",
                "decision": "pivot",
            },
        )
        await draft(
            path + "/ledger",
            {
                "title": "Workshop prep",
                "kind": "hours",
                "amount": "4",
                "day": now.date().isoformat(),
            },
        )
        if not mock_muse:
            await draft(
                path + "/ledger",
                {
                    "title": "Checklist workshop",
                    "kind": "income",
                    "amount": "240",
                    "day": (now - timedelta(days=35)).date().isoformat(),
                },
            )
            await draft(
                path + "/ledger",
                {
                    "title": "Pilot supplies",
                    "kind": "expense",
                    "amount": "120",
                    "day": now.date().isoformat(),
                },
            )
        contact = await draft(path + "/leads", {"name": "Sample customer", "stage": "qualified"})
        await draft(
            path + "/outreach",
            {
                "lead_id": contact,
                "subject": "Review the pilot outline",
                "body": "Could we discuss which checklist steps would be useful?",
            },
        )
        details = (await owner.get(API + path)).raise_for_status().json()
        assert details["project"]["score"] == 91
        assert details["experiments"][0]["value"]["decision"] == "pivot"
        assert Decimal(details["revenue"]["effective_hourly"]) == 30
        assert Decimal(details["revenue"]["runway_months"]) == 5
        assert len(details["drafts"]) == 1
        print(
            f"{mode} · Idea 91/100 · $30 effective hourly rate · 5 months estimated runway · Outreach draft saved"
        )

        await draft("/intelligence/watches", {"kind": "company", "term": LAB_SUBJECT})
        report = (await owner.get(API + "/intelligence")).raise_for_status().json()
        trend = report["trends"][0]
        assert trend["watch"]["value"]["term"] == LAB_SUBJECT
        note = next(record for record in records if record["type"] == "research_note")
        if not mock_muse:
            await post("/intelligence/evidence", note["payload"])
        else:
            assert (
                sum(
                    item["source"]["url"] == "https://example.invalid/cedar/vendor-checklist"
                    for item in report["digest"]
                )
                == 1
            )
            assert sum(trend[key] for key in ("current_count", "previous_count")) == 3
            today = (await owner.get(DASH + "/planning/today")).raise_for_status().json()
            assert today["news"][0]["source"]["url"] == report["digest"][0]["source"]["url"]
        subject = {"subject": LAB_SUBJECT, "focus": "company"}
        research = await post("/intelligence/research", subject)
        assert {"fact", "estimate", "opinion"} <= {item["kind"] for item in research["evidence"]}
        assert all(item["source"]["url"] for item in research["evidence"])
        print(
            f"  Research brief includes {len(research['evidence'])} individually dated citations."
        )

        if mock_muse:
            draft_task = await post(
                "/intelligence/research-task", subject | {"source": "muse-lab-demo"}
            )
            task = "/muse/tasks/" + draft_task["id"]
            assert (await muse.get("/muse/tasks")).raise_for_status().json()["tasks"] == []
            (
                await owner.post(DASH + task + "/decision", json={"approved": True})
            ).raise_for_status()
            claim = {"claim_id": str(uuid4())}
            assert (await muse.post(task + "/claim", json=claim)).raise_for_status().json()[
                "expected_type"
            ] == "research_note"
            note.update(
                id=str(uuid4()),
                dedupe_key="lab-demo:task-result",
                task_id=draft_task["id"],
                **claim,
            )
            note["payload"]["claims"][0]["text"] = (
                "A dated sample interview corroborates the checklist."
            )
            assert (await muse.post("/ingest", json=note)).raise_for_status().json()[
                "status"
            ] == "accepted"
            result = await post("/intelligence/research", subject)
            assert any("corroborates" in item["statement"] for item in result["evidence"])
            print("  Muse received the task after approval and attached a cited result.")


async def main() -> None:
    with TemporaryDirectory(prefix="jarvis-lab-demo-") as directory:
        root = Path(directory)
        await exercise(root / "local", mock_muse=False)
        await exercise(root / "mock-muse", mock_muse=True)


if __name__ == "__main__":
    asyncio.run(main())
