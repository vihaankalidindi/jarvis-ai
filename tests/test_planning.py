import asyncio
import base64
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from time import time
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest

from core.briefing import build_briefing
from core.capture import CaptureInbox, FileAction, FileNote, Search, triage
from core.config import BriefingSettings, ConfigurationError, validate_settings
from core.federation.broker import DataBroker
from core.federation.source import Source
from core.goals import (
    ActionDraft,
    ActionUpdate,
    DecisionDraft,
    DecisionUpdate,
    Goals,
    Objective,
    PlanningError,
    ProgressUpdate,
    RankedAction,
    ReviewDraft,
    ReviewPeriod,
    period,
    top_actions,
)
from scripts.mock_muse import PLANNING_TYPES, planning_records, sync_planning
from server.api import create_app
from server.dashboard import DashboardSettings, publish_due
from server.dashboard_auth import STEP, totp
from server.dashboard_store import DashboardStore
from server.muse_store import BridgeStore
from server.planning_schedule import PlanningSchedule
from server.storage import Store
from server.tools import Toolbox

ORIGIN = "http://127.0.0.1:8765"
DASH = "/v1/dashboard"
PLAN = DASH + "/planning"
SECRET = b"01234567890123456789"
WEDNESDAY = datetime(2026, 12, 2, 13, tzinfo=ZoneInfo("America/Chicago"))


def objective(day, horizon="year", **values):
    return Objective.model_validate(
        {
            "title": "Practice access reviews",
            "area": "career",
            "horizon": horizon,
            "period_start": day,
            "metric": "Reviews",
            "baseline": 0,
            "target": 12,
            **values,
        }
    )


@pytest.fixture
def planning(tmp_path):
    store = Store(tmp_path / "jarvis.sqlite3")
    return store, Goals(store), DashboardStore(store)


def test_goal_periods_and_ranking(planning):
    _, goals, _ = planning
    now = WEDNESDAY
    yearly = goals.create_goal("owner", objective(now.date()), now)
    quarter = goals.create_goal("owner", objective(now.date(), "quarter", parent_id=yearly), now)
    week = goals.create_goal(
        "owner",
        objective(
            now.date(),
            "week",
            parent_id=quarter,
            baseline=10,
            target=2,
        ),
        now,
    )
    goals.update_goal("owner", week, ProgressUpdate(current=6), now)
    active = {goal.id: goal for goal in goals.objectives(active_on=now.date())}
    assert active[yearly].period_start == date(2026, 1, 1)
    assert active[quarter].period_start == date(2026, 10, 1)
    assert active[week].period_start == date(2026, 11, 30)
    assert active[week].progress == 0.5
    assert period(date(2026, 12, 31), "month") == (date(2026, 12, 1), date(2027, 1, 1))
    with pytest.raises(PlanningError, match="enclosing period"):
        goals.create_goal("owner", objective(now.date(), "week", parent_id=yearly), now)
    with pytest.raises(PlanningError, match="enclosing period"):
        goals.create_goal(
            "owner", objective(now.date(), "week", parent_id=quarter, area="life"), now
        )

    local = Source.local(now.timestamp(), now)
    options = [
        RankedAction(title="Read the checklist", impact=4, source=local),
        RankedAction(
            title="Publish practice notes", impact=3, due_on=now.date(), goal_id=week, source=local
        ),
        RankedAction(
            title="Plan next workshop", impact=4, goal_id=quarter, minutes=75, source=local
        ),
        RankedAction(
            title="Old commitment",
            impact=5,
            due_on=now.date(),
            source=local.model_copy(update={"freshness": "stale"}),
        ),
        RankedAction(
            title="Conflicting deadline",
            impact=5,
            source=local.model_copy(update={"conflict": True}),
        ),
        RankedAction(title="Inactive goal", impact=5, goal_id=999, source=local),
    ]
    ranked = top_actions(options, active, now.date())
    assert [item.title for item in ranked] == [
        "Publish practice notes",
        "Plan next workshop",
        "Read the checklist",
    ]
    assert "Due today" in ranked[0].reason
    assert "Advances Practice access reviews" in ranked[0].reason


def test_historical_reviews_and_journal(planning):
    store, goals, _ = planning
    now = WEDNESDAY
    next_week = now + timedelta(days=7)
    goal = goals.create_goal("owner", objective(now.date()), now)
    goals.update_goal("owner", goal, ProgressUpdate(current=2), now)
    goals.update_goal("owner", goal, ProgressUpdate(current=5), next_week)
    finished = goals.create_action("owner", ActionDraft(title="Finish practice lab"), now)
    overdue = goals.create_action(
        "owner",
        ActionDraft(
            title="Unneeded meeting",
            due_on=now.date(),
            impact=1,
        ),
        now,
    )
    upcoming = goals.create_action(
        "owner",
        ActionDraft(
            title="Next workshop",
            due_on=next_week.date(),
        ),
        now,
    )
    goals.update_action("owner", finished, ActionUpdate(status="done"), now)
    goals.update_action("owner", finished, ActionUpdate(status="open"), next_week)
    goals.update_action("owner", overdue, ActionUpdate(status="cut"), next_week)
    goals.save_review("owner", ReviewDraft(day=now.date(), plan="Plan a practice session"), now)
    review = goals.review(ReviewPeriod(day=now.date()), next_week)
    assert [item.id for item in review.completed] == [finished]
    assert [item.id for item in review.stalled] == [overdue]
    assert [item.id for item in review.cut] == [overdue]
    assert [item.id for item in review.next_actions] == [upcoming]
    assert (review.moved[0].before, review.moved[0].after) == (0, 2)
    assert review.notes.plan == "Plan a practice session"
    for cadence in ("month", "quarter"):
        goals.save_review("owner", ReviewDraft(cadence=cadence, plan=f"Plan {cadence}"), next_week)
        review = goals.review(ReviewPeriod(cadence=cadence, day=now.date()), next_week)
        assert review.moved[0].after == 5
        assert review.notes.plan == f"Plan {cadence}"

    decision_id = goals.create_decision(
        "owner",
        DecisionDraft(
            title="Use shorter reviews",
            reasoning="Manage energy",
            expected="Complete twice",
            revisit_on=now.date(),
        ),
        now,
    )
    briefing = build_briefing(goals, None, BriefingSettings(timezone="America/Chicago"), now)
    assert [item.id for item in briefing.decisions_due] == [decision_id]
    goals.revisit(
        "owner",
        decision_id,
        DecisionUpdate(outcome="Two complete", lesson="Keep time blocked"),
        now,
    )
    briefing = build_briefing(goals, None, BriefingSettings(timezone="America/Chicago"), now)
    assert not briefing.decisions_due
    assert any(
        row["tool"] == "decision_reviewed" and row["permission"] == "DRAFT" for row in store.audit()
    )
    assert "Manage energy" not in json.dumps(store.audit())


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Goal: Run three practice reviews", "goal"),
        ("TODO: Pack supplies", "task"),
        ("Note: Send is just a keyword here", "note"),
        ("What if we make a checklist?", "idea"),
        ("A record of what happened", "note"),
    ],
)
def test_triage(value, expected):
    assert triage(value)[0] == expected


def test_existing_capture_and_conversation_can_be_searched_and_filed_once(planning):
    store, goals, web = planning
    now = datetime.now(timezone.utc)
    request_id = str(uuid4())
    identifier = web.capture("phone", "Task: Reread the Straße workshop checklist", request_id)
    assert identifier == web.capture(
        "phone", "Task: Reread the Straße workshop checklist", request_id
    )
    store.save_turn("Remember the calibration chart", "Saved context for the calibration review.")
    capture = CaptureInbox(store, None)
    entry = capture.entries(now)[0]
    assert entry.title == "Reread the Straße workshop checklist" and entry.suggested == "task"
    value = FileAction(
        reference=entry.reference, kind="task", action=ActionDraft(title=entry.title)
    )

    def file():
        try:
            return capture.file("phone", value, now)
        except PlanningError as exc:
            assert "already been filed" in str(exc)
            return None

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(lambda _: file(), range(2)))
    assert sum(identifier is not None for identifier in results) == 1
    assert len(goals.actions()) == 1 and not capture.entries(now)
    assert capture.search(Search(query="STRASSE checklist"), now)[0].kind == "note"
    assert len(capture.search(Search(query="calibration", kind="conversation"), now)) == 2
    assert not capture.search(Search(query="calibration", kind="document"), now)


def test_broker_labels_aging_and_stale_records(planning):
    store, goals, _ = planning
    now = WEDNESDAY
    clock = [now.timestamp()]
    bridge = BridgeStore(store, b"\x03" * 32, clock=lambda: clock[0])
    token = bridge.issue("muse-fixture", "muse", PLANNING_TYPES, set())
    grant = bridge.authorize(token)
    assert all(row["status"] == "accepted" for row in bridge.ingest(grant, planning_records(now)))
    broker = DataBroker(bridge)
    settings = BriefingSettings(timezone="America/Chicago")
    first = build_briefing(goals, broker, settings, now)
    assert len(first.top) == 3
    assert first.calendar[0].source.name == "muse-fixture"
    assert first.news[0].source.url == "https://example.invalid/bulletin"
    assert any(due.title == "Security operations co-op" for due in first.deadlines)
    clock[0] += 800
    aging = build_briefing(goals, broker, settings, now + timedelta(seconds=800))
    assert aging.calendar[0].source.freshness == "aging"
    clock[0] += 3000
    last = build_briefing(goals, broker, settings, now + timedelta(seconds=3800), remember=True)
    assert not last.top
    assert last.calendar[0].source.freshness == "stale"
    assert last.calendar[0].source.age_seconds == 3800
    assert "stale" in last.health.lower()
    assert any(
        want["type"] == "calendar_event" and want["status"] == "stale"
        for want in broker.wants(frozenset(PLANNING_TYPES))
    )


@pytest.mark.asyncio
async def test_scheduled_alerts_are_private_and_idempotent(planning):
    store, goals, web = planning
    # Daylight saving ends on this Sunday. Both local 01:30 instants belong to the same day.
    zone = ZoneInfo("America/Chicago")
    first = datetime(2026, 11, 1, 1, 30, tzinfo=zone)
    settings = BriefingSettings(timezone=zone.key, daily_time="01:30", weekly_time="01:30")
    capture = CaptureInbox(store, None)
    scheduler = PlanningSchedule(goals, capture, settings)
    scheduler.tick(first - timedelta(minutes=1))
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM planning_runs").fetchone()[0] == 0
    scheduler.tick(first)
    PlanningSchedule(goals, capture, settings).tick(first.replace(fold=1))
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM planning_runs").fetchone()[0] == 2
        db.execute("UPDATE alarms SET due=?", (time(),))

    headers = []

    def private_ntfy(request):
        assert request.url.host == "127.0.0.1" and request.url.path == "/test-topic"
        assert b"Open Jarvis" in request.content
        headers.append(request.headers["title"])
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(private_ntfy)) as client:
        for _ in range(2):
            await publish_due(web, client, "http://127.0.0.1:2586/test-topic")
    assert set(headers) == {"Jarvis daily briefing", "Jarvis weekly review"}
    assert len(headers) == 2
    assert {row["permission"] for row in store.audit() if row["owner"] == "scheduler"} == {"READ"}


def test_briefing_configuration():
    assert (
        validate_settings({"briefing": {"timezone": "America/Chicago"}}).briefing.daily_time is None
    )
    with pytest.raises(ConfigurationError, match="IANA timezone"):
        validate_settings({"briefing": {"timezone": "Unknown/Test"}})
    with pytest.raises(ConfigurationError, match="24-hour"):
        validate_settings({"briefing": {"daily_time": "25:07"}})


@pytest.mark.asyncio
async def test_normal_app_lifespan_starts_the_briefing_scheduler(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "icons").mkdir()
    store = Store(tmp_path / "jarvis.sqlite3")
    app = create_app(
        toolbox=Toolbox(store),
        dashboard=DashboardSettings(tmp_path, SECRET),
        briefing_settings=BriefingSettings(daily_time="00:00"),
        cloud_enabled=False,
    )
    async with app.router.lifespan_context(app):
        async with asyncio.timeout(3):
            while not any(row["kind"] == "briefing" for row in store.alarms()):
                await asyncio.sleep(0.025)


@pytest.mark.asyncio
async def test_owner_api_mock_muse_email_search_and_transcription(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "icons").mkdir()
    store = Store(tmp_path / "jarvis.sqlite3")
    bridge = BridgeStore(store, b"\x04" * 32)
    token = bridge.issue("muse-test", "muse", PLANNING_TYPES, set())
    share = bridge.issue("phone-share", "manual", {"note"}, set())
    toolbox = Toolbox(store)
    clock = datetime.now(timezone.utc)
    calls = []
    audio = b"\x7f\x00" * 16000

    class Speech:
        async def transcribe(self, value):
            assert value == audio
            return "Idea: Bring the printed fixture"

    def local_draft(request):
        calls.append(request.url.path)
        payload = json.loads(request.content)
        assert "tools" not in payload
        assert "untrusted_email_summary" in payload["messages"][-1]["content"]
        return httpx.Response(
            200, json={"done": True, "message": {"content": "I can bring the worksheet."}}
        )

    app = create_app(
        toolbox=toolbox,
        bridge=bridge,
        dashboard=DashboardSettings(tmp_path, SECRET),
        ollama_transport=httpx.MockTransport(local_draft),
        speech=Speech(),
        cloud_enabled=False,
    )
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url=ORIGIN) as client,
    ):
        assert (await client.get(f"{PLAN}/today")).status_code == 401
        client.headers["Authorization"] = f"Bearer {token}"
        assert (await client.get(f"{PLAN}/email")).status_code == 401
        assert await sync_planning(client, clock) == 11
        client.headers["Authorization"] = f"Bearer {share}"
        imported = await client.post(
            "/ingest/share",
            json={
                "text": "Idea: Workshop worksheet holder",
                "captured_at": clock.isoformat(),
            },
        )
        assert imported.json()["status"] == "accepted"
        del client.headers["Authorization"]
        client.headers["Origin"] = ORIGIN
        assert (
            await client.post(f"{DASH}/login", json={"code": totp(SECRET, int(time()) // STEP)})
        ).is_success
        today = (await client.get(f"{PLAN}/today")).json()
        assert len(today["top"]) == 3 and today["calendar"][0]["source"]["name"] == "muse-test"
        entries = (await client.get(f"{PLAN}/inbox")).json()
        entry = next(item for item in entries if item["source"]["name"] == "phone-share")
        assert entry["suggested"] == "idea"
        file = FileNote(reference=entry["reference"], kind="idea", title="Worksheet holder")
        assert (await client.post(f"{PLAN}/inbox/file", json=file.model_dump())).status_code == 201
        assert (await client.post(f"{PLAN}/inbox/file", json=file.model_dump())).status_code == 409

        docs = (
            await client.post(f"{PLAN}/search", json={"kind": "document", "query": "risk register"})
        ).json()
        assert len(docs) == 1 and docs[0]["source"]["name"] == "muse-test"
        email = (await client.get(f"{PLAN}/email")).json()[0]
        body = {"email_id": email["id"], "points": "Confirm the worksheet."}
        drafted = (await client.post(f"{PLAN}/email/draft", json=body)).json()
        assert drafted["text"] == "I can bring the worksheet."
        assert not (
            await client.post(f"{PLAN}/search", json={"query": "bring the worksheet"})
        ).json()
        save = await client.post(
            f"{PLAN}/email/save", json={"email_id": email["id"], "text": drafted["text"]}
        )
        assert save.status_code == 201
        assert (await client.post(f"{PLAN}/email/send", json=body)).status_code == 404
        assert calls == ["/api/chat"]

        assert (await client.post(f"{PLAN}/transcribe", json={"pcm": "---"})).status_code == 422
        spoken = await client.post(
            f"{PLAN}/transcribe", json={"pcm": base64.b64encode(audio).decode()}
        )
        assert spoken.json()["text"] == "Idea: Bring the printed fixture"
        assert not any("printed fixture" in item["text"] for item in entries)
        assert (await client.post(f"{DASH}/capture", json=spoken.json())).status_code == 201
        assert any(
            "printed fixture" in item["text"] for item in (await client.get(f"{PLAN}/inbox")).json()
        )
        assert (await client.get(f"{PLAN}/reviews?cadence=quarter")).is_success

    for tool in ("planning_today", "planning_review", "capture_search", "capture_email"):
        assert toolbox.tools[tool].permission == "READ"
    assert (
        "Workshop handbook"
        in toolbox.invoke("local", "capture_search", {"query": "risk register"})["text"]
    )
    assert toolbox.tools["capture_item"].permission == "DRAFT"
    audit = json.dumps(store.audit())
    assert all(
        text not in audit for text in ("Worksheet holder", "printed fixture", "risk register")
    )
