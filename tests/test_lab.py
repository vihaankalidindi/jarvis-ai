import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from time import time
from uuid import UUID, uuid4

import httpx
import pytest

from core.config import BriefingSettings
from core.development import DevelopmentError
from core.federation.broker import DataBroker
from core.federation.schemas import ResearchClaim
from core.income import (
    INCOME_TYPES,
    Experiment,
    IncomeLab,
    IncomeProject,
    Lead,
    LedgerDraft,
    Outreach,
    Rubric,
)
from core.intelligence import INTELLIGENCE_TYPES, Intelligence, Research, Watch
from core.lab_store import LabDraft, LabStore
from scripts.mock_muse import LAB_PROJECT, LAB_SUBJECT, lab_records, sync_records
from server.api import create_app
from server.dashboard import DashboardSettings
from server.dashboard_auth import STEP, totp
from server.muse_store import BridgeStore
from server.storage import Store
from server.tools import Toolbox

NOW = datetime(2026, 12, 6, 15, tzinfo=timezone.utc)
ORIGIN = "http://127.0.0.1:8765"
DASH = "/v1/dashboard"
API = DASH + "/lab"
SECRET = b"01234567890123456789"
TYPES = set(INCOME_TYPES) | set(INTELLIGENCE_TYPES)


@pytest.fixture
def workspace(tmp_path):
    store = Store(tmp_path / "jarvis.sqlite3")
    clock = [NOW.timestamp()]
    bridge = BridgeStore(store, b"\x41" * 32, clock=lambda: clock[0])
    lab = LabStore(store, bridge.vault)
    return store, bridge, lab, clock


def seed(bridge):
    grant = bridge.authorize(bridge.issue("muse-lab-test", "muse", TYPES, set(), tasks=True))
    assert all(item["status"] == "accepted" for item in bridge.ingest(grant, lab_records(NOW)))
    return grant


def save(lab, kind, value, project=None):
    draft = LabDraft(id=uuid4(), value=value)
    assert lab.save("owner", kind, draft, NOW, project=project) == 1
    return draft.id


def test_ranked_ideas_and_encrypted_revision_conflicts_are_local(workspace):
    store, bridge, lab, _ = workspace
    seed(bridge)
    initial = IncomeProject(
        title="Confidential vendor review",
        summary="Small paid pilot",
        reserve=600,
        scores=Rubric(market=4, advantage=5, speed=4, cost=5, risk=4, career=5),
    )
    draft = LabDraft(id=uuid4(), value=initial)
    assert lab.save("owner", "project", draft, NOW) == 1
    assert lab.save("owner", "project", draft, NOW) == 1
    save(lab, "project", IncomeProject(title="Later idea", summary="Gather evidence first"))
    changed = LabDraft(
        id=draft.id, revision=1, value=initial.model_copy(update={"stage": "testing"})
    )
    assert lab.save("owner", "project", changed, NOW) == 2
    with pytest.raises(DevelopmentError, match="has changed"):
        lab.save("owner", "project", draft, NOW)
    overview = IncomeLab(lab, DataBroker(bridge)).overview(NOW)
    assert overview.projects[0].value.stage == "testing"
    assert overview.projects[0].score == 91 and overview.projects[1].score is None
    assert overview.ideas[0].payload.title == LAB_PROJECT
    assert overview.ideas[0].source.name == "muse-lab-test"
    assert b"Confidential vendor review" not in store.path.read_bytes()
    assert "Confidential vendor review" not in json.dumps(store.audit())
    assert sum(row["tool"] == "lab_project_saved" for row in store.audit()) == 3


def test_ledger_uses_currency_and_preserves_equivalent_duplicate_lines(workspace):
    _, bridge, lab, _ = workspace
    grant = seed(bridge)
    project = save(
        lab, "project", IncomeProject(title=LAB_PROJECT, summary="Run one pilot", reserve=600)
    )
    save(
        lab,
        "ledger",
        LedgerDraft(title="Time spent", kind="hours", amount=4, day=NOW.date()),
        project,
    )
    matching = LedgerDraft(title="Pilot supplies", kind="expense", amount=120, day=NOW.date())
    save(lab, "ledger", matching, project)
    value = next(row for row in lab_records(NOW) if row["type"] == "revenue_entry")
    assert (
        bridge.ingest(
            grant,
            [value | {"dedupe_key": "lab-cad", "payload": value["payload"] | {"currency": "CAD"}}],
        )[0]["status"]
        == "accepted"
    )
    result = IncomeLab(lab, DataBroker(bridge)).detail(project, NOW)
    assert result.revenue.income == 240 and result.revenue.expense == 120
    assert result.revenue.hours == 4 and result.revenue.effective_hourly == 30
    assert result.revenue.runway_months == 5 and result.revenue.count == 3
    assert {item.name for item in result.revenue.sources} == {"Jarvis", "muse-lab-test"}
    save(lab, "ledger", matching, project)
    result = IncomeLab(lab, DataBroker(bridge)).detail(project, NOW)
    assert result.revenue.expense == 240 and result.revenue.count == 4
    assert result.revenue.runway_months == Decimal("2.50")


def test_experiment_needs_result_and_outreach_requires_the_projects_lead(workspace):
    _, _, lab, _ = workspace
    with pytest.raises(ValueError, match="observed result"):
        Experiment(
            title="Try the pilot",
            hypothesis="A workshop is useful",
            cheapest_test="One interview",
            metric="One request for follow-up",
            decision="scale",
        )
    project = save(lab, "project", IncomeProject(title="Project A", summary="First idea"))
    other = save(lab, "project", IncomeProject(title="Project B", summary="Second idea"))
    lead = save(lab, "lead", Lead(name="Sample lead", contact="sample@example.invalid"), project)
    value = LabDraft(
        id=uuid4(), value=Outreach(lead_id=lead, subject="Outline", body="Review the example.")
    )
    with pytest.raises(DevelopmentError, match="lead from this project"):
        lab.save("owner", "outreach", value, NOW, project=other, lead=lead)
    assert lab.save("owner", "outreach", value, NOW, project=project, lead=lead) == 1


def test_news_dedup_and_watch_trends_use_explicit_source_dates(workspace):
    _, bridge, lab, clock = workspace
    grant = seed(bridge)
    article = next(row for row in lab_records(NOW) if row["type"] == "news_item")
    comparison = article | {
        "dedupe_key": "other-regulation-news",
        "payload": {
            "title": "Regulation update",
            "summary": "A newer bulletin on policy.",
            "url": "https://example.invalid/policy",
            "published_at": NOW.isoformat(),
        },
    }
    assert bridge.ingest(grant, [comparison])[0]["status"] == "accepted"
    save(lab, "watch", Watch(kind="company", term=LAB_SUBJECT))
    save(lab, "watch", Watch(kind="role", term="Risk analyst"))
    save(lab, "watch", Watch(kind="topic", term="Unused topic", active=False))
    intel = Intelligence(lab, DataBroker(bridge), BriefingSettings(timezone="America/Chicago"))
    report = intel.overview(NOW)
    company = next(trend for trend in report.trends if trend.watch.value.kind == "company")
    assert (company.current_count, company.previous_count) == (2, 1)
    assert len(report.digest) == 2 and len(report.trends) == 2
    assert report.digest[0].source.url == "https://example.invalid/cedar/vendor-checklist"
    assert {signal.kind for signal in company.signals} == {"news", "role"}
    assert company.signals[0].source.age_seconds == 0
    clock[0] += 11000
    report = intel.overview(NOW + timedelta(seconds=11000))
    assert report.digest[0].source.freshness == "stale"
    assert report.digest[0].source.age_seconds == 11000


def test_cited_research_distinguishes_claims_and_rejects_unsafe_links(workspace):
    _, bridge, lab, _ = workspace
    seed(bridge)
    intel = Intelligence(lab, DataBroker(bridge), BriefingSettings())
    result = intel.research(Research(subject=LAB_SUBJECT, focus="company"), NOW)
    assert {item.kind for item in result.evidence} == {"fact", "report", "estimate", "opinion"}
    assert all(item.source.url.startswith("https://example.invalid/") for item in result.evidence)
    assert len(set(item.number for item in result.evidence)) == len(result.evidence)
    assert intel.research(Research(subject="something absent", focus="market"), NOW).evidence == []
    with pytest.raises(ValueError, match="source URL"):
        ResearchClaim(
            kind="fact",
            title="Bad link",
            text="Example",
            published_on=NOW.date(),
            url="javascript:alert(1)",
        )


def test_bridge_upgrade_extends_manual_ingest_without_extending_a_muse_grant(workspace):
    store, bridge, _, clock = workspace
    token = bridge.issue("original-source", "muse", {"idea"}, set())
    with store.connect() as db:
        db.execute("UPDATE bridge_sources SET writes='[\"note\"]' WHERE name='manual'")
    upgraded = BridgeStore(store, b"\x41" * 32, clock=lambda: clock[0])
    assert {"note", "research_note"} <= upgraded.source("manual").writes
    assert upgraded.authorize(token).writes == {"idea"}


@pytest.mark.asyncio
async def test_owner_lab_audits_drafts_and_gates_a_muse_research_task(workspace, tmp_path):
    store, bridge, _, clock = workspace
    now = datetime.now(timezone.utc)
    clock[0] = now.timestamp()
    (tmp_path / "assets").mkdir()
    (tmp_path / "icons").mkdir()
    token = bridge.issue("muse-lab", "muse", TYPES, set(), tasks=True)
    invalid_reference = False
    model_calls = []

    def local_model(request):
        body = json.loads(request.content)
        assert "tools" not in body
        assert "untrusted_evidence" in body["messages"][-1]["content"]
        model_calls.append(body["model"])
        reply = {
            "interpretations": [
                {
                    "text": "The cited checklist informs the pilot.",
                    "references": [99 if invalid_reference else 1],
                }
            ]
        }
        return httpx.Response(200, json={"message": {"content": json.dumps(reply)}})

    toolbox = Toolbox(store)
    app = create_app(
        toolbox=toolbox,
        bridge=bridge,
        dashboard=DashboardSettings(tmp_path, SECRET),
        cloud_enabled=False,
        ollama_transport=httpx.MockTransport(local_model),
    )
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}
        ) as owner,
        httpx.AsyncClient(
            transport=transport, base_url=ORIGIN, headers={"Authorization": f"Bearer {token}"}
        ) as muse,
    ):
        assert (await muse.get(API + "/income")).status_code == 401
        assert await sync_records(muse, lab_records(now)) == 8
        (
            await owner.post(DASH + "/login", json={"code": totp(SECRET, int(time()) // STEP)})
        ).raise_for_status()

        async def post(path, value):
            return (await owner.post(API + path, json=value)).raise_for_status().json()

        project_id = str(uuid4())
        await post(
            "/income/projects",
            {
                "id": project_id,
                "value": {"title": LAB_PROJECT, "summary": "Run a small pilot.", "reserve": "600"},
            },
        )
        duplicate = await owner.post(
            API + "/income/projects",
            json={
                "id": str(uuid4()),
                "value": {
                    "title": "Another project",
                    "summary": "Sample",
                    "ledger_label": LAB_PROJECT,
                },
            },
        )
        assert duplicate.status_code == 409
        project = "/income/projects/" + project_id
        lead_id = str(uuid4())
        await post(project + "/leads", {"id": lead_id, "value": {"name": "Private fixture lead"}})
        await post(
            project + "/outreach",
            {
                "id": str(uuid4()),
                "value": {
                    "lead_id": lead_id,
                    "subject": "Private draft",
                    "body": "Review the test outline.",
                },
            },
        )
        assert (await owner.post(API + project + "/send", json={})).status_code == 404
        result = (await owner.get(API + project)).raise_for_status().json()
        assert result["revenue"]["net"] == "120" and len(result["drafts"]) == 1
        await post(
            "/intelligence/watches",
            {"id": str(uuid4()), "value": {"kind": "company", "term": LAB_SUBJECT}},
        )
        today = (await owner.get(DASH + "/planning/today")).raise_for_status().json()
        assert today["news"][0]["source"]["url"] == "https://example.invalid/cedar/vendor-checklist"
        research = {"subject": LAB_SUBJECT, "focus": "company"}
        result = await post("/intelligence/research", research | {"synthesize": True})
        assert result["analysis_status"] == "local" and result["analysis"][0]["references"] == [1]
        invalid_reference = True
        result = await post("/intelligence/research", research | {"synthesize": True})
        assert (
            result["analysis_status"] == "unavailable"
            and result["evidence"]
            and not result["analysis"]
        )
        task = await post("/intelligence/research-task", research | {"source": "muse-lab"})
        UUID(task["id"])
        task_path = "/muse/tasks/" + task["id"]
        claim = str(uuid4())
        assert (await muse.get("/muse/tasks")).json() == {"tasks": []}
        assert (await muse.post(task_path + "/claim", json={"claim_id": claim})).status_code == 409
        sources = (await owner.get(DASH + "/muse/sources")).raise_for_status().json()
        assert sources["tasks"][0]["status"] == "pending"
        assert LAB_SUBJECT in sources["tasks"][0]["instructions"]
        (
            await owner.post(DASH + task_path + "/decision", json={"approved": True})
        ).raise_for_status()
        result = (
            (await muse.post(task_path + "/claim", json={"claim_id": claim}))
            .raise_for_status()
            .json()
        )
        assert result["expected_type"] == "research_note"
        note = next(row for row in lab_records(now) if row["type"] == "research_note")
        note.update(dedupe_key="research-result", task_id=task["id"], claim_id=claim)
        note["payload"]["claims"][0]["text"] = "A second dated source confirms the checklist."
        assert (await muse.post("/ingest", json=note)).raise_for_status().json()[
            "status"
        ] == "accepted"
        result = await post("/intelligence/research", research)
        assert any("second dated source" in item["statement"] for item in result["evidence"])
        assert len(model_calls) == 2
    assert b"Private fixture lead" not in store.path.read_bytes()
    assert "Private draft" not in json.dumps(store.audit())
    assert (
        "Intelligence"
        in toolbox.invoke("local", "imported_records", {"type": "research_note"})["text"]
    )
