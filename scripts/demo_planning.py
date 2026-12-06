"""Exercise local and mock Muse planning from a disposable database."""

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time

import httpx

from scripts.mock_muse import PLANNING_TYPES, sync_planning
from server.api import create_app
from server.dashboard import DashboardSettings
from server.dashboard_auth import STEP, totp
from server.muse_store import BridgeStore
from server.storage import Store
from server.tools import Toolbox

ORIGIN = "http://127.0.0.1:8765"
DASH = "/v1/dashboard"
SECRET = b"01234567890123456789"


async def exercise(directory: Path, muse: bool) -> None:
    directory.mkdir()
    (directory / "assets").mkdir()
    (directory / "icons").mkdir()
    store = Store(directory / "jarvis.sqlite3")
    bridge = BridgeStore(store, b"\x02" * 32) if muse else None

    def local_reply(request: httpx.Request) -> httpx.Response:
        data = json.loads(request.content)
        assert request.url.path == "/api/chat" and "tools" not in data
        return httpx.Response(
            200,
            json={
                "done": True,
                "message": {"content": "Hi, I can bring a printed worksheet to the workshop."},
            },
        )

    app = create_app(
        dashboard=DashboardSettings(directory, SECRET),
        toolbox=Toolbox(store),
        bridge=bridge,
        ollama_transport=httpx.MockTransport(local_reply),
        cloud_enabled=False,
    )
    transport = httpx.ASGITransport(app=app)
    now = datetime.now(timezone.utc)
    day = now.date().isoformat()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=transport,
            base_url=ORIGIN,
            headers={"Origin": ORIGIN},
        ) as owner,
    ):
        (
            await owner.post(f"{DASH}/login", json={"code": totp(SECRET, int(time()) // STEP)})
        ).raise_for_status()

        async def get(path: str) -> dict | list:
            return (await owner.get(f"{DASH}/planning{path}")).raise_for_status().json()

        async def post(path: str, value: dict) -> dict:
            return (
                (await owner.post(f"{DASH}/planning{path}", json=value)).raise_for_status().json()
            )

        if bridge is not None:
            token = bridge.issue("muse-planning-demo", "muse", PLANNING_TYPES, set())
            async with httpx.AsyncClient(
                transport=transport,
                base_url=ORIGIN,
                headers={"Authorization": f"Bearer {token}"},
            ) as source:
                count = await sync_planning(source, now)
                assert count == 11
                print(f"Mock Muse synced {count} synthetic items through the ingest API.")
            goal_entry = next(item for item in await get("/inbox") if item["suggested"] == "goal")
            assert goal_entry["source"]["name"] == "muse-planning-demo"
            goal = await post(
                "/inbox/file",
                {
                    "reference": goal_entry["reference"],
                    "kind": "goal",
                    "goal": {
                        "title": goal_entry["title"],
                        "area": "career",
                        "horizon": "quarter",
                        "period_start": day,
                        "metric": "Practice reviews",
                        "baseline": 0,
                        "target": 4,
                    },
                },
            )
            learning = next(
                item
                for item in await get("/inbox")
                if item["title"] == "Study the risk scoring example"
            )
            await post(
                "/inbox/file",
                {
                    "reference": learning["reference"],
                    "kind": "task",
                    "action": {
                        "title": learning["title"],
                        "goal_id": goal["id"],
                        "learning": True,
                        "impact": 4,
                    },
                },
            )
            matches = await post("/search", {"query": "risk register", "kind": "document"})
            assert matches[0]["title"] == "Workshop handbook"
            email = (await get("/email"))[0]
            draft = await post(
                "/email/draft",
                {"email_id": email["id"], "points": "Confirm I can bring the worksheet."},
            )
            await post("/email/save", {"email_id": email["id"], "text": draft["text"]})
            print(
                "Filed an imported objective and learning task, searched the imported handbook, and saved a reviewed reply draft."
            )
        else:
            goal = await post(
                "/goals",
                {
                    "title": "Build a local workshop routine",
                    "area": "life",
                    "horizon": "year",
                    "period_start": day,
                    "metric": "Practice reviews",
                    "baseline": 0,
                    "target": 12,
                },
            )
            (
                await owner.post(
                    f"{DASH}/capture", json={"text": "Task: Read the practice rubric."}
                )
            ).raise_for_status()
            entry = (await get("/inbox"))[0]
            assert entry["suggested"] == "task"
            await post(
                "/inbox/file",
                {
                    "reference": entry["reference"],
                    "kind": "task",
                    "action": {
                        "title": entry["title"],
                        "goal_id": goal["id"],
                        "due_on": day,
                        "learning": True,
                    },
                },
            )
            third = await post("/actions", {"title": "Clear workshop notes", "impact": 2})
            await post(f"/actions/{third['id']}/status", {"status": "done"})
        await post(f"/goals/{goal['id']}/progress", {"current": 1})
        await post(
            "/decisions",
            {
                "title": "Start with short practice reviews",
                "reasoning": "Keep the first session easy to schedule.",
                "expected": "Complete one exercise on time.",
                "revisit_on": day,
            },
        )
        await post("/reviews", {"plan": "Schedule the next practice review."})
        review = await get("/reviews")
        assert review["moved"] and review["notes"]["plan"]
        briefing = await get("/today")
        assert briefing["learning"] and briefing["decisions_due"]
        if muse:
            assert briefing["calendar"] and briefing["news"] and len(briefing["top"]) == 3
            assert {item["source"]["name"] for item in briefing["top"]} == {
                "Jarvis",
                "muse-planning-demo",
            }
        else:
            assert not briefing["calendar"] and not briefing["news"] and len(briefing["top"]) == 1
        print("Mock Muse briefing" if muse else "Local briefing")
        for number, action in enumerate(briefing["top"], start=1):
            print(f"  {number}. {action['title']} · {action['source']['name']}")
        print(f"  {briefing['health']}")


async def main() -> None:
    with TemporaryDirectory(prefix="jarvis-planning-demo-") as path:
        root = Path(path)
        await exercise(root / "local", muse=False)
        await exercise(root / "muse", muse=True)


if __name__ == "__main__":
    asyncio.run(main())
