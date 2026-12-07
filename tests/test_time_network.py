import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from time import time
from uuid import uuid4

import httpx
import pytest

from core.config import BriefingSettings
from core.federation.broker import DataBroker
from core.federation.schemas import SPECS
from core.goals import Goals
from core.time_network import agenda
from server.api import create_app
from server.dashboard import DashboardSettings
from server.dashboard_auth import STEP, totp
from server.muse_store import BridgeStore
from server.storage import Store
from server.tools import Toolbox

SECRET = b"01234567890123456789"
BASE = "http://127.0.0.1:8765"
PREFIX = "/v1/dashboard/organize"


def record(kind, key, payload, now):
    return {
        "id": str(uuid4()),
        "source": "muse",
        "type": kind,
        "domain": SPECS[kind].domain,
        "payload": payload,
        "observed_at": now.isoformat(),
        "fetched_at": now.isoformat(),
        "confidence": 1,
        "provenance": {"app": "Mock Muse schedule"},
        "dedupe_key": key,
    }


def sample(now):
    start = now.replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=1)
    return [
        record(
            "calendar_event",
            "class",
            {
                "title": "Risk class",
                "start": start.isoformat(),
                "end": (start + timedelta(minutes=90)).isoformat(),
            },
            now,
        ),
        record(
            "assignment",
            "assignment",
            {
                "course": "Risk 101",
                "title": "Control review",
                "due_at": (start + timedelta(days=3)).isoformat(),
                "completed": False,
            },
            now,
        ),
        record(
            "grade",
            "grade",
            {"course": "Risk 101", "title": "Quiz", "score": "8", "maximum": "10"},
            now,
        ),
        record(
            "contact_interaction",
            "meeting",
            {
                "contact_label": "Sample Mentor",
                "channel": "meeting",
                "occurred_at": now.isoformat(),
                "summary": "Met at the campus career fair.",
            },
            now,
        ),
    ]


def test_focus_avoids_imported_class_and_reads_coursework(tmp_path):
    current = datetime.now(timezone.utc)
    now = current.replace(hour=8, minute=0, second=0, microsecond=0)
    if now > current:
        now -= timedelta(days=1)
    store = Store(tmp_path / "jarvis.sqlite3")
    bridge = BridgeStore(store, b"\x17" * 32)
    grant = bridge.authorize(
        bridge.issue(
            "muse-schedule",
            "muse",
            {
                "calendar_event",
                "assignment",
                "grade",
                "contact_interaction",
            },
            set(),
        )
    )
    assert all(row["status"] == "accepted" for row in bridge.ingest(grant, sample(now)))
    settings = BriefingSettings(timezone="UTC")
    view = agenda(DataBroker(bridge), Goals(store), settings, now)
    assert view.events[0].source.name == "muse-schedule"
    assert view.assignments[0].title == "Control review"
    assert view.grades[0].score == "8"
    assert view.focus and len(view.focus) == 5
    assert all(
        not (block.start < event.end and block.end > event.start)
        for block in view.focus
        for event in view.events
    )
    assert any("Risk 101" in block.title for block in view.focus)


@pytest.mark.asyncio
async def test_signed_in_network_drafts_and_one_use_action_approvals(tmp_path):
    now = datetime.now(timezone.utc)
    (tmp_path / "assets").mkdir()
    (tmp_path / "icons").mkdir()
    store = Store(tmp_path / "jarvis.sqlite3")
    bridge = BridgeStore(store, b"\x18" * 32)
    grant = bridge.authorize(bridge.issue("muse-contact", "muse", {"contact_interaction"}, set()))
    assert bridge.ingest(grant, [sample(now)[-1]])[0]["status"] == "accepted"
    calls = []
    toolbox = Toolbox(store)
    toolbox.tools["calendar_create"] = replace(
        toolbox.tools["calendar_create"],
        run=lambda args: calls.append(args.title) or "Event added.",
    )
    toolbox.tools["reminder_create"] = replace(
        toolbox.tools["reminder_create"],
        run=lambda args: calls.append(args.title) or "Reminder added.",
    )
    app = create_app(
        toolbox=toolbox,
        bridge=bridge,
        dashboard=DashboardSettings(tmp_path, SECRET),
        briefing_settings=BriefingSettings(timezone="UTC"),
        cloud_enabled=False,
    )
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url=BASE, headers={"Origin": BASE}) as owner,
    ):
        assert (await owner.get(PREFIX + "/network")).status_code == 401
        (
            await owner.post(
                "/v1/dashboard/login", json={"code": totp(SECRET, int(time()) // STEP)}
            )
        ).raise_for_status()
        assert (await owner.get(PREFIX + "/time")).status_code == 200
        identifier = str(uuid4())
        contact = {
            "id": identifier,
            "value": {
                "name": "Sample Mentor",
                "met_at": "Campus career fair",
                "cares_about": "Student projects",
                "can_help_them": "Share a risk template",
            },
        }
        assert (
            await owner.post(PREFIX + "/network/contacts", json=contact)
        ).raise_for_status().json()["revision"] == 1
        assert (await owner.post(PREFIX + "/network/contacts", json=contact)).json()[
            "revision"
        ] == 1
        people = (await owner.get(PREFIX + "/network")).raise_for_status().json()
        assert people["contacts"][0]["last_source"]["name"] == "muse-contact"
        assert people["contacts"][0]["value"]["met_at"] == "Campus career fair"
        contact["revision"] = 1
        contact["value"]["cares_about"] = "Student research"
        assert (
            await owner.post(PREFIX + "/network/contacts", json=contact)
        ).raise_for_status().json()["revision"] == 2
        stale = {**contact, "revision": 1, "value": {**contact["value"], "cares_about": "Old"}}
        assert (await owner.post(PREFIX + "/network/contacts", json=stale)).status_code == 409
        followup_id = str(uuid4())
        followup = {
            "id": followup_id,
            "value": {
                "contact_id": identifier,
                "kind": "thank_you",
                "due_on": (now + timedelta(days=2)).date().isoformat(),
            },
        }
        (await owner.post(PREFIX + "/network/followups", json=followup)).raise_for_status()
        (
            await owner.post(
                PREFIX + "/network/drafts",
                json={
                    "id": str(uuid4()),
                    "value": {
                        "contact_id": identifier,
                        "kind": "informational_interview",
                        "subject": "Private interview",
                        "body": "Could we discuss your risk work?",
                    },
                },
            )
        ).raise_for_status()
        request = (
            (await owner.post(PREFIX + f"/network/followups/{followup_id}/remind", json={}))
            .raise_for_status()
            .json()
        )
        assert "Thank You" in request["summary"] and not calls
        approval = "/v1/dashboard/approvals/" + request["id"]
        assert (await owner.post(approval, json={"approved": True})).raise_for_status().json()[
            "result"
        ] == "Reminder added."
        assert (await owner.post(approval, json={"approved": True})).status_code == 409
        start = now + timedelta(days=3)
        block = {
            "title": "Risk study",
            "start": start.isoformat(),
            "end": (start + timedelta(hours=1)).isoformat(),
            "reason": "Study",
        }
        request = (await owner.post(PREFIX + "/time/propose", json=block)).raise_for_status().json()
        assert len(calls) == 1
        (
            await owner.post("/v1/dashboard/approvals/" + request["id"], json={"approved": False})
        ).raise_for_status()
        assert len(calls) == 1
        request = (await owner.post(PREFIX + "/time/propose", json=block)).raise_for_status().json()
        (
            await owner.post("/v1/dashboard/approvals/" + request["id"], json={"approved": True})
        ).raise_for_status()
        assert calls == ["Thank You · Sample Mentor", "Risk study"]
        followup["revision"] = 1
        followup["value"]["done"] = True
        assert (
            await owner.post(PREFIX + "/network/followups", json=followup)
        ).raise_for_status().json()["revision"] == 2
        assert (
            await owner.post(PREFIX + f"/network/followups/{followup_id}/remind", json={})
        ).status_code == 404
    assert b"Private interview" not in store.path.read_bytes()
    assert "Private interview" not in json.dumps(store.audit())
    assert {item["tool"] for item in store.audit()} >= {
        "time_read",
        "network_read",
        "calendar_create",
        "reminder_create",
    }
