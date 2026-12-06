"""Run the career and study workflows with local and mock Muse data."""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time

import httpx

from scripts.mock_muse import DEVELOPMENT_TYPES, SAMPLE_NOTES, development_records, sync_records
from server.api import create_app
from server.dashboard import DashboardSettings
from server.dashboard_auth import STEP, totp
from server.muse_store import BridgeStore
from server.storage import Store
from server.tools import Toolbox

DASH = "/v1/dashboard"
API = DASH + "/development"
ORIGIN = "http://127.0.0.1:8765"
SECRET = b"01234567890123456789"


def local_drafting(request: httpx.Request) -> httpx.Response:
    message = json.loads(request.content)
    assert request.url.path == "/api/chat" and "tools" not in message
    return httpx.Response(
        200,
        json={
            "done": True,
            "message": {"content": "I prepared audit evidence for a sample risk assessment."},
        },
    )


async def exercise(directory: Path, *, muse: bool) -> None:
    (directory / "assets").mkdir(parents=True)
    (directory / "icons").mkdir()
    store = Store(directory / "jarvis.sqlite3")
    bridge = BridgeStore(store, b"\x06" * 32) if muse else None
    app = create_app(
        dashboard=DashboardSettings(directory, SECRET),
        toolbox=Toolbox(store),
        bridge=bridge,
        ollama_transport=httpx.MockTransport(local_drafting),
        cloud_enabled=False,
    )
    transport = httpx.ASGITransport(app=app)
    now = datetime.now(timezone.utc)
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

        async def get(path: str):
            return (await owner.get(API + path)).raise_for_status().json()

        async def post(path: str, value: dict):
            return (await owner.post(API + path, json=value)).raise_for_status().json()

        if bridge is not None:
            token = bridge.issue("muse-career-demo", "muse", DEVELOPMENT_TYPES, set())
            async with httpx.AsyncClient(
                transport=transport,
                base_url=ORIGIN,
                headers={"Authorization": f"Bearer {token}"},
            ) as source:
                count = await sync_records(source, development_records(now))
                assert count == len(DEVELOPMENT_TYPES)
            print(f"Mock Muse delivered {count} sample records through the ingest API.")
            listing = (await get("/career"))["postings"][0]
            role_id = (await post("/roles/import", {"id": listing["id"]}))["id"]
            reported = (await get(f"/roles/{role_id}/evidence"))["updates"][0]
            await post(
                "/roles/evidence",
                {
                    "kind": "application_status",
                    "id": reported["id"],
                    "role_id": role_id,
                    "revision": 0,
                },
            )
            sources = await get("/learning-sources")
            note = next(item for item in sources if item["kind"] == "note")
            document = next(item for item in sources if item["kind"] == "document")
            project = await post(
                "/projects/import", {"id": note["id"], "kind": "note", "category": "recovery"}
            )
            study_source = {"kind": "document", "id": document["id"]}
            card_input = {"source": study_source}
        else:
            print("Local career and study workflow")
            role_id = (
                await post(
                    "/roles",
                    {
                        "organization": "Example College",
                        "title": "IT risk intern",
                        "stage": "applied",
                        "description": "Build audit evidence and contribute to risk assessment.",
                    },
                )
            )["id"]
            project = await post(
                "/projects",
                {
                    "title": "Document a practice restore",
                    "category": "recovery",
                    "objective": "Use a disposable dataset to rehearse file recovery.",
                },
            )
            study_source = None
            card_input = {"text": SAMPLE_NOTES}

        role = next(item for item in (await get("/career"))["roles"] if item["id"] == role_id)
        assert role["stage"] == "applied"
        await post(f"/roles/{role_id}/follow-up", {"at": (now + timedelta(days=2)).isoformat()})
        preview = await post(
            f"/roles/{role_id}/materials/preview",
            {
                "kind": "resume",
                "evidence": "I prepared audit evidence for a sample risk assessment.",
            },
        )
        await post(f"/roles/{role_id}/materials/save", {"kind": "resume", "text": preview["text"]})
        assert (await get(f"/roles/{role_id}/materials"))[0]["version"] == 1
        print(f"  Tracked {role['title']}, scheduled a follow-up, and saved resume version 1.")

        project_path = f"/projects/{project['id']}"
        milestone = await post(
            project_path + "/milestones", {"title": "Confirm sample file integrity"}
        )
        await post(project_path + f"/milestones/{milestone['id']}", {"done": True})
        await post(
            project_path + "/log",
            {"title": "Sample restored", "details": "File checksums matched."},
        )
        portfolio = await post(project_path + "/preview", {"kind": "portfolio"})
        assert "Confirm sample file integrity" in portfolio["text"]
        await post(project_path + "/drafts", portfolio)
        skill = await post("/skills", {"name": "Technical writing", "level": 2})
        await post(
            f"/skills/{skill['id']}/evidence",
            {
                "kind": "project",
                "title": "Restore summary",
                "details": "Recorded the validation results.",
                "project_id": project["id"],
            },
        )
        print("  Recorded a completed lab milestone and saved a versioned portfolio draft.")

        plan = await post("/study", {"title": "Recovery and risk fundamentals"})
        plan_path = f"/study/{plan['id']}"
        cards = await post("/study/preview", card_input)
        assert (await post(plan_path + "/cards", {"cards": cards, "source": study_source}))[
            "added"
        ] == 4
        card = (await get(plan_path + "/cards"))[0]
        await post(
            plan_path + f"/cards/{card['id']}", {"rating": "good", "revision": card["revision"]}
        )
        assert len(await get(plan_path + "/cards")) == 3
        assert len(await get(plan_path + "/quiz")) == 4
        print("  Generated four flashcards and a quiz, then scheduled a card for later review.")


async def main() -> None:
    with TemporaryDirectory(prefix="jarvis-development-demo-") as path:
        directory = Path(path)
        await exercise(directory / "local", muse=False)
        await exercise(directory / "muse", muse=True)


if __name__ == "__main__":
    asyncio.run(main())
