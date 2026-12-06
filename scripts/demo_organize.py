"""Exercise private time and relationship flows against disposable API data."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from uuid import uuid4

import httpx

from core.config import BriefingSettings
from scripts.mock_muse import ORGANIZE_TYPES, organize_records, sync_records
from server.api import create_app
from server.dashboard import DashboardSettings
from server.dashboard_auth import STEP, totp
from server.muse_store import BridgeStore
from server.storage import Store
from server.tools import Toolbox

BASE = "http://127.0.0.1:8765"
API = "/v1/dashboard/organize"
SECRET = b"01234567890123456789"


async def exercise(root: Path, mock: bool) -> None:
    root.mkdir()
    (root / "assets").mkdir()
    (root / "icons").mkdir()
    store = Store(root / "jarvis.sqlite3")
    bridge = BridgeStore(store, b"\x28" * 32)
    toolbox = Toolbox(store)
    actions: list[str] = []
    for name in ("calendar_create", "reminder_create"):
        toolbox.tools[name] = replace(
            toolbox.tools[name], run=lambda args: actions.append(args.title) or "Saved."
        )
    app = create_app(
        toolbox=toolbox,
        bridge=bridge,
        dashboard=DashboardSettings(root, SECRET),
        briefing_settings=BriefingSettings(timezone="UTC"),
        cloud_enabled=False,
    )
    token = bridge.issue("muse-organize-demo", "muse", ORGANIZE_TYPES, set()) if mock else ""
    now = datetime.now(timezone.utc)
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url=BASE, headers={"Origin": BASE}) as owner,
        httpx.AsyncClient(
            transport=transport,
            base_url=BASE,
            headers={"Authorization": f"Bearer {token}"} if token else {},
        ) as muse,
    ):
        (
            await owner.post(
                "/v1/dashboard/login", json={"code": totp(SECRET, int(time()) // STEP)}
            )
        ).raise_for_status()
        if mock:
            assert await sync_records(muse, organize_records(now)) == 5
        agenda = (await owner.get(API + "/time")).raise_for_status().json()
        if mock:
            assert agenda["events"][0]["source"]["name"] == "muse-organize-demo"
            assert agenda["assignments"][0]["course"] == "Risk 101"
            assert agenda["grades"][0]["score"] == "8"
            assert agenda["focus"]
            assert all(
                not (block["start"] < event["end"] and block["end"] > event["start"])
                for block in agenda["focus"]
                for event in agenda["events"]
            )
        identifier = str(uuid4())
        (
            await owner.post(
                API + "/network/contacts",
                json={
                    "id": identifier,
                    "value": {
                        "name": "Sample Mentor",
                        "met_at": "Campus career fair",
                        "cares_about": "Student projects",
                        "can_help_them": "Share a project outline",
                    },
                },
            )
        ).raise_for_status()
        followup = str(uuid4())
        (
            await owner.post(
                API + "/network/followups",
                json={
                    "id": followup,
                    "value": {
                        "contact_id": identifier,
                        "kind": "thank_you",
                        "due_on": (now + timedelta(days=2)).date().isoformat(),
                        "context": "Thank them for the advice",
                    },
                },
            )
        ).raise_for_status()
        (
            await owner.post(
                API + "/network/drafts",
                json={
                    "id": str(uuid4()),
                    "value": {
                        "contact_id": identifier,
                        "kind": "informational_interview",
                        "subject": "Could we talk?",
                        "body": "I would appreciate hearing about your work.",
                    },
                },
            )
        ).raise_for_status()
        people = (await owner.get(API + "/network")).raise_for_status().json()
        assert people["contacts"][0]["value"]["name"] == "Sample Mentor"
        assert len(people["drafts"]) == len(people["followups"]) == 1
        if mock:
            assert people["contacts"][0]["last_source"]["name"] == "muse-organize-demo"
        request = (
            (await owner.post(API + f"/network/followups/{followup}/remind", json={}))
            .raise_for_status()
            .json()
        )
        assert request["id"] and not actions
        (
            await owner.post("/v1/dashboard/approvals/" + request["id"], json={"approved": True})
        ).raise_for_status()
        assert actions == ["Thank You · Sample Mentor"]
        block = {
            "title": "Study · Risk 101",
            "start": (now + timedelta(days=3)).isoformat(),
            "end": (now + timedelta(days=3, minutes=75)).isoformat(),
            "reason": "Coursework",
        }
        request = (await owner.post(API + "/time/propose", json=block)).raise_for_status().json()
        assert len(actions) == 1
        (
            await owner.post("/v1/dashboard/approvals/" + request["id"], json={"approved": True})
        ).raise_for_status()
        assert actions[-1] == "Study · Risk 101"
        print(
            f"{'Mock Muse' if mock else 'Local'} · {len(agenda['events'])} events · "
            "contact and draft saved · reminder and calendar approved"
        )


async def main() -> None:
    with TemporaryDirectory(prefix="jarvis-organize-") as directory:
        await exercise(Path(directory) / "local", False)
        await exercise(Path(directory) / "muse", True)


if __name__ == "__main__":
    asyncio.run(main())
