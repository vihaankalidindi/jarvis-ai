import json
from datetime import datetime, timedelta, timezone
from time import time
from uuid import UUID

import httpx
import pytest

from core.career import (
    Career,
    DeadlineCheck,
    EvidenceChange,
    FollowUp,
    RoleDraft,
    RoleEdit,
    keyword_match,
    mail_stage,
)
from core.career_content import Answer, assess
from core.development import DevelopmentError, Drafts
from core.federation.broker import DataBroker
from core.federation.schemas import CareerDeadline, EmailSummary
from core.skills import (
    EvidenceDraft,
    LogDraft,
    MilestoneDraft,
    MilestoneEdit,
    ProjectDraft,
    ProjectEdit,
    ProjectFromNote,
    SkillDraft,
    Skills,
    project_draft,
)
from core.study import GradeCard, PlanDraft, QuizAnswer, Study, from_notes, interval
from scripts.mock_muse import (
    DEVELOPMENT_TYPES,
    SAMPLE_COMPANY,
    SAMPLE_NOTES,
    SAMPLE_ROLE,
    development_records,
    sync_records,
)
from server.api import create_app
from server.dashboard import DashboardSettings
from server.dashboard_auth import STEP, totp
from server.muse_store import BridgeStore
from server.storage import Store
from server.tools import Toolbox

ORIGIN = "http://127.0.0.1:8765"
DASH = "/v1/dashboard"
API = DASH + "/development"
SECRET = b"01234567890123456789"
NOW = datetime(2026, 12, 6, 15, tzinfo=timezone.utc)


@pytest.fixture
def workspace(tmp_path):
    store = Store(tmp_path / "jarvis.sqlite3")
    clock = [NOW.timestamp()]
    bridge = BridgeStore(store, b"\x05" * 32, clock=lambda: clock[0])
    grant = bridge.authorize(bridge.issue("muse-development", "muse", DEVELOPMENT_TYPES, set()))
    results = bridge.ingest(grant, development_records(NOW))
    assert all(row["status"] == "accepted" for row in results)
    return store, bridge, grant, clock


def test_import_and_update_application_with_matching_muse_evidence(workspace):
    store, bridge, grant, _ = workspace
    career = Career(store, DataBroker(bridge))
    posting = career.postings()[0]
    identifier = career.import_posting("owner", posting.id, NOW)
    assert career.import_posting("owner", posting.id, NOW) == identifier

    later = NOW + timedelta(seconds=10)
    updated = next(row for row in development_records(later) if row["type"] == "job_posting")
    assert bridge.ingest(grant, [updated])[0]["status"] == "accepted"
    assert career.import_posting("owner", UUID(updated["id"]), later) == identifier
    role = career.role(identifier)
    assert role.stage == "researching" and role.title == SAMPLE_ROLE
    evidence = career.evidence(role)
    assert evidence.updates[0].source.name == "muse-development"
    assert career.role(identifier).stage == "researching"
    career.use_evidence(
        "owner",
        EvidenceChange(
            role_id=identifier,
            revision=role.revision,
            kind="application_status",
            id=evidence.updates[0].id,
        ),
        NOW,
    )
    role = career.role(identifier)
    assert role.stage == "applied" and role.applied_on == NOW.date()
    with pytest.raises(DevelopmentError, match="changed"):
        career.use_evidence(
            "owner",
            EvidenceChange(
                role_id=identifier,
                revision=0,
                kind="email_summary",
                id=evidence.mail[0].id,
            ),
            NOW,
        )
    career.use_evidence(
        "owner",
        EvidenceChange(
            role_id=identifier,
            revision=role.revision,
            kind="email_summary",
            id=evidence.mail[0].id,
        ),
        NOW,
    )
    assert career.role(identifier).stage == "interviewing"
    career.use_evidence(
        "owner",
        EvidenceChange(
            role_id=identifier,
            revision=2,
            kind="application_status",
            id=evidence.updates[0].id,
        ),
        NOW,
    )
    assert career.role(identifier).stage == "interviewing"
    assert [item.stage for item in career.evidence(role).history] == [
        "interviewing",
        "applied",
        "researching",
    ]
    assert len(career.roles()) == 1


def test_unrelated_mail_and_conflicting_stage_language_do_not_make_an_update(workspace):
    store, bridge, _, _ = workspace
    career = Career(store, DataBroker(bridge))
    identifier = career.create(
        "owner", RoleDraft(organization=SAMPLE_COMPANY, title="IT help desk"), NOW
    )
    assert not career.evidence(career.role(identifier)).mail
    assert (
        mail_stage(
            EmailSummary(
                subject="Application confirmation",
                summary="A later message included an interview invitation.",
                sender_label="Workshop",
                received_at=NOW,
            )
        )
        is None
    )


def test_followup_reschedules_one_private_alarm_and_role_edits_are_versioned(workspace):
    store, _, _, _ = workspace
    career = Career(store, None)
    original = RoleDraft(organization="Example Workshop", title="IT support")
    identifier = career.create("owner", original, NOW)
    future = FollowUp(at=NOW + timedelta(days=1))
    alarm = career.follow_up("owner", identifier, future, NOW)
    assert career.follow_up("owner", identifier, future, NOW) == alarm
    next_time = NOW + timedelta(days=2)
    assert career.follow_up("owner", identifier, FollowUp(at=next_time), NOW) == alarm
    assert career.role(identifier).follow_up_at == next_time.timestamp()
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM alarms").fetchone()[0] == 1
    with pytest.raises(DevelopmentError, match="future"):
        career.follow_up("owner", identifier, FollowUp(at=NOW), NOW)
    edit = RoleEdit(
        role=original.model_copy(update={"contact": "Workshop coordinator"}), revision=0
    )
    career.update("owner", identifier, edit, NOW)
    with pytest.raises(DevelopmentError, match="changed"):
        career.update("owner", identifier, edit, NOW)
    assert career.role(identifier).contact == "Workshop coordinator"


def test_deadline_verification_binds_exact_date_source_and_freshness(workspace):
    store, bridge, _, clock = workspace
    career = Career(store, DataBroker(bridge))
    imported = next(item for item in career.deadlines(NOW) if item.category == "scholarship")
    assert imported.verification_state == "check_source"
    career.verify("owner", DeadlineCheck(id=imported.id, fingerprint=imported.fingerprint), NOW)
    assert (
        next(item for item in career.deadlines(NOW) if item.id == imported.id).verification_state
        == "confirmed"
    )
    clock[0] += 86401
    with pytest.raises(DevelopmentError, match="Refresh"):
        career.verify("owner", DeadlineCheck(id=imported.id, fingerprint=imported.fingerprint), NOW)
    assert (
        next(item for item in career.deadlines(NOW) if item.id == imported.id).verification_state
        == "check_source"
    )
    local = career.create(
        "owner",
        RoleDraft(
            organization="Cedar Workshop",
            title="Workshop placement",
            due_at=NOW + timedelta(days=6),
            url="https://example.invalid/placement",
        ),
        NOW,
    )
    item = next(item for item in career.deadlines(NOW) if item.id == f"role:{local}")
    updated = RoleDraft.model_validate(
        career.role(local).model_dump(include=set(RoleDraft.model_fields))
    )
    updated.due_at += timedelta(days=1)
    career.update("owner", local, RoleEdit(role=updated, revision=0), NOW)
    with pytest.raises(DevelopmentError, match="Refresh"):
        career.verify("owner", DeadlineCheck(id=item.id, fingerprint=item.fingerprint), NOW)
    explicit = career.add_deadline(
        "owner",
        CareerDeadline(
            category="career_fair",
            title="Workshop fair",
            organization="Example College",
            due_at=NOW + timedelta(days=4),
            url="https://example.invalid/fair",
        ),
        NOW,
    )
    assert any(item.id == f"local:{explicit}" for item in career.deadlines(NOW))


def test_keyword_matching_and_draft_versions(workspace):
    store, _, _, _ = workspace
    check = keyword_match(
        "Risk assessments, audit evidence, and Python. Python helps.",
        "Prepared audit evidence using Python.",
    )
    assert "audit evidence" in check.matched and "python" in check.matched
    assert "risk" in check.missing
    assert "python" in keyword_match("Python", "Pythonista").missing
    drafts = Drafts(store)
    drafts.save("owner", 1, "resume", "First", NOW, check)
    drafts.save("owner", 1, "resume", "Second", NOW, check)
    drafts.save("owner", 1, "readme", "Local project", NOW)
    assert [(item.version, item.text) for item in drafts.versions(1, ("resume",))] == [
        (2, "Second"),
        (1, "First"),
    ]
    assert drafts.versions(1, ("readme",))[0].version == 1


def test_project_plan_skill_gaps_and_generated_portfolio(workspace):
    store, bridge, _, _ = workspace
    skills = Skills(store, DataBroker(bridge))
    item = next(record for record in skills.materials() if record.kind == "note")
    assert item.source.name == "muse-development"
    draft = ProjectFromNote(kind="note", id=item.id, category="recovery")
    project = skills.import_project("owner", draft, NOW)
    assert skills.import_project("owner", draft, NOW) == project
    milestone = skills.add_milestone(
        "owner", project, MilestoneDraft(title="Verify file integrity")
    )
    skills.finish("owner", project, milestone, MilestoneEdit(done=True))
    skills.add_log(
        "owner",
        project,
        LogDraft(title="Sample restore", details="Restored a disposable dataset."),
        NOW,
    )
    result = skills.project(project)
    edit = ProjectEdit(
        project=ProjectDraft(
            title=result.title,
            category=result.category,
            objective="Rehearse a verified sample restore.",
        ),
        revision=result.revision,
    )
    skills.update_project("owner", project, edit, NOW + timedelta(minutes=1))
    with pytest.raises(DevelopmentError, match="Refresh"):
        skills.update_project("owner", project, edit, NOW)
    result = skills.project(project)
    assert result.objective == edit.project.objective and result.revision == 1
    for kind in ("readme", "writeup", "blog", "portfolio"):
        assert "Verify file integrity" in project_draft(result, kind)
    assert "Restored a disposable dataset." in project_draft(result, "readme")
    skill = skills.save_skill("owner", SkillDraft(name="Technical writing", level=2), NOW)
    skills.add_evidence(
        "owner",
        skill,
        EvidenceDraft(
            kind="project",
            title="Recovery portfolio",
            details="Explained the test results.",
            project_id=project,
        ),
        NOW,
    )
    gap = next(item for item in skills.gaps("internship") if item.name == "Technical writing")
    assert gap.current == gap.target == 2 and gap.evidence_count == 1
    assert any(
        item.name == "Risk assessment" and item.current == 0 for item in skills.gaps("risk_analyst")
    )


def test_cards_quizzes_and_spaced_repetition(workspace):
    store, bridge, _, _ = workspace
    skills = Skills(store, DataBroker(bridge))
    study = Study(store)
    notes = next(item for item in skills.materials() if item.kind == "document")
    drafts = from_notes(notes.text)
    assert len(drafts) == 4
    assert from_notes("```text\nThing: example\n```") == []
    plan = study.save_plan("owner", PlanDraft(title="Security fundamentals", target_on=NOW.date()))
    assert study.add_cards("owner", plan, drafts, NOW.date(), notes) == 4
    assert study.add_cards("owner", plan, drafts, NOW.date(), notes) == 0
    card = study.cards(plan)[0]
    quiz = study.quiz(plan)[0]
    assert card.source_name == "muse-development"
    assert quiz.card_id == card.id and len(quiz.choices) == 4
    assert study.grade_quiz(plan, QuizAnswer(card_id=card.id, choice=card.answer)).correct
    with pytest.raises(DevelopmentError, match="choose one"):
        study.grade_quiz(plan, QuizAnswer(card_id=card.id, choice="Arbitrary answer"))
    assert study.grade(
        "owner", plan, card.id, GradeCard(rating="good", revision=0), NOW
    ) == NOW.date() + timedelta(days=3)
    assert study.plans(NOW.date())[0].due == 3
    assert study.plans(NOW.date() + timedelta(days=3))[0].due == 4
    with pytest.raises(DevelopmentError, match="already reviewed"):
        study.grade("owner", plan, card.id, GradeCard(rating="again", revision=0), NOW)
    assert interval(179, "easy") == 180 and interval(3, "again") == 1


def test_mock_interview_feedback_points_to_covered_and_missing_ideas():
    result = assess(
        Answer(question_id="log-triage", text="I would verify the timestamp and preserve evidence.")
    )
    assert len(result.covered) == 2
    assert len(result.improve) == 1
    with pytest.raises(DevelopmentError, match="question"):
        assess(Answer(question_id="unknown", text="An answer"))


@pytest.mark.asyncio
async def test_owner_routes_mock_muse_and_local_model(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "icons").mkdir()
    store = Store(tmp_path / "jarvis.sqlite3")
    bridge = BridgeStore(store, b"\x05" * 32)
    token = bridge.issue("muse-dev", "muse", DEVELOPMENT_TYPES, set())
    toolbox = Toolbox(store)
    model_calls = []

    def ollama(request):
        payload = json.loads(request.content)
        assert request.url.path == "/api/chat" and "tools" not in payload
        model_calls.append(payload)
        if "format" in payload:
            return httpx.Response(
                200,
                json={
                    "message": {
                        "content": json.dumps(
                            {
                                "cards": [
                                    {
                                        "prompt": "Why test restorations?",
                                        "answer": "To verify recoverability.",
                                    }
                                ],
                            }
                        )
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "done": True,
                "message": {"content": "Practice risk assessment and prepare audit evidence."},
            },
        )

    app = create_app(
        toolbox=toolbox,
        bridge=bridge,
        dashboard=DashboardSettings(tmp_path, SECRET),
        ollama_transport=httpx.MockTransport(ollama),
        cloud_enabled=False,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=ORIGIN,
            headers={"Origin": ORIGIN},
        ) as client,
    ):
        assert (await client.get(f"{API}/career")).status_code == 401
        client.headers["Authorization"] = f"Bearer {token}"
        assert (
            await client.post(
                f"{API}/roles", json={"organization": "Unauthorized", "title": "Example"}
            )
        ).status_code == 401
        assert await sync_records(client, development_records(datetime.now(timezone.utc))) == len(
            DEVELOPMENT_TYPES
        )
        del client.headers["Authorization"]
        assert (
            await client.post(f"{DASH}/login", json={"code": totp(SECRET, int(time()) // STEP)})
        ).is_success
        board = (await client.get(f"{API}/career")).raise_for_status().json()
        assert not board["roles"]
        assert board["postings"][0]["source"]["name"] == "muse-dev"
        posting = board["postings"][0]
        role = (
            (await client.post(f"{API}/roles/import", json={"id": posting["id"]}))
            .raise_for_status()
            .json()["id"]
        )
        preview = (
            (
                await client.post(
                    f"{API}/roles/{role}/materials/preview",
                    json={
                        "kind": "resume",
                        "evidence": "I wrote private practice reports.",
                    },
                )
            )
            .raise_for_status()
            .json()
        )
        assert "audit evidence" in preview["keywords"]["matched"]
        assert "untrusted_posting" in model_calls[0]["messages"][-1]["content"]
        assert (await client.get(f"{API}/roles/{role}/materials")).json() == []
        assert (
            await client.post(
                f"{API}/roles/{role}/materials/save",
                json={
                    "kind": "resume",
                    "text": "My reviewed practice report.",
                },
            )
        ).status_code == 201
        assert (await client.get(f"{API}/roles/{role}/materials")).json()[0]["version"] == 1
        assert (await client.post(f"{API}/roles/{role}/materials/send", json={})).status_code == 404

        notes = (await client.get(f"{API}/learning-sources")).json()
        document = next(item for item in notes if item["kind"] == "document")
        plan = (await client.post(f"{API}/study", json={"title": "Security fundamentals"})).json()[
            "id"
        ]
        source = {"kind": "document", "id": document["id"]}
        cards = (
            (await client.post(f"{API}/study/preview", json={"source": source}))
            .raise_for_status()
            .json()
        )
        assert len(cards) == len(from_notes(SAMPLE_NOTES))
        assert (
            await client.post(f"{API}/study/{plan}/cards", json={"cards": cards, "source": source})
        ).json()["added"] == 4
        assert len((await client.get(f"{API}/study/{plan}/quiz")).json()) == 4
        free_form = (
            (
                await client.post(
                    f"{API}/study/preview",
                    json={
                        "text": "Run a recovery exercise to check backups before an actual outage.",
                    },
                )
            )
            .raise_for_status()
            .json()
        )
        assert free_form[0]["answer"] == "To verify recoverability."
        assert "untrusted_notes" in model_calls[1]["messages"][-1]["content"]
        today = (await client.get(f"{DASH}/planning/today")).raise_for_status().json()
        assert any(item["title"] == "Cybersecurity study grant" for item in today["deadlines"])

    assert "Security Risk Intern" in toolbox.invoke("local", "career_pipeline", {})["text"]
    for name in ("career_pipeline", "skills_gaps", "study_plans"):
        assert toolbox.tools[name].permission == "READ"
    audit = json.dumps(store.audit())
    assert "I wrote private practice reports" not in audit
    assert "My reviewed practice report" not in audit
