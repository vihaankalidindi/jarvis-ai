"""Skill evidence, role gaps, and private defensive lab project records."""

from datetime import date, datetime
from sqlite3 import Connection, Row
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StrictBool, field_validator

from .development import (
    Body,
    DevelopmentError,
    Key,
    Revision,
    Snapshot,
    editable_snapshot,
    recorded,
    snapshots,
)
from .federation.broker import DataBroker, Database
from .federation.schemas import Assignment, Contract, Document, Label, Note, Summary, public_url
from .federation.source import Source

Level = Annotated[int, Field(strict=True, ge=0, le=4)]
Track = Literal["internship", "security_analyst", "risk_analyst", "security_lead"]
LabKind = Literal["readme", "writeup", "blog", "portfolio"]
NoteKind = Literal["note", "document"]

REQUIREMENTS: dict[Track, tuple[tuple[str, int], ...]] = {
    "internship": (
        ("Networking", 2),
        ("Access management", 1),
        ("Risk assessment", 1),
        ("Technical writing", 2),
    ),
    "security_analyst": (
        ("Networking", 2),
        ("Log analysis", 3),
        ("Incident response", 2),
        ("Access management", 2),
    ),
    "risk_analyst": (
        ("Risk assessment", 3),
        ("Control testing", 2),
        ("Technical writing", 3),
        ("Stakeholder communication", 2),
    ),
    "security_lead": (
        ("Incident response", 3),
        ("Risk assessment", 3),
        ("Control testing", 3),
        ("Stakeholder communication", 4),
    ),
}


class SkillDraft(Contract):
    name: Label
    level: Level


class EvidenceDraft(Contract):
    kind: Literal["project", "certification", "writeup", "coursework"]
    title: Label
    details: Summary
    url: Label | None = None
    project_id: Key | None = None

    _url = field_validator("url")(public_url)


class Evidence(EvidenceDraft):
    id: Key
    added: float


class Skill(SkillDraft):
    id: Key
    updated: float
    evidence: list[Evidence]


class Gap(Contract):
    name: str
    current: Level
    target: Level
    evidence_count: int


class ProjectDraft(Contract):
    title: Label
    category: Literal["monitoring", "hardening", "access_review", "recovery", "risk", "other"]
    objective: Summary


class MilestoneDraft(Contract):
    title: Label
    due_on: date | None = None


class MilestoneEdit(Contract):
    done: StrictBool


class Milestone(MilestoneDraft):
    id: Key
    done: bool


class LogDraft(Contract):
    title: Label
    details: Summary


class LogEntry(LogDraft):
    id: Key
    added: float


class Project(ProjectDraft):
    id: Key
    created: float
    updated: float
    revision: Revision
    milestones: list[Milestone]
    log: list[LogEntry]


class ProjectEdit(Contract):
    project: ProjectDraft
    revision: Revision


class ProjectFromNote(Contract):
    kind: NoteKind
    id: UUID
    category: Literal["monitoring", "hardening", "access_review", "recovery", "risk", "other"]


class LearningSource(Contract):
    id: UUID
    kind: NoteKind
    title: Label
    text: Body
    source: Source


class PortfolioOption(Contract):
    kind: LabKind


class PortfolioDraft(PortfolioOption):
    text: Body


def project_draft(project: Project, kind: LabKind) -> str:
    completed = [item.title for item in project.milestones if item.done]
    schedule = [
        f"- [{'x' if item.done else ' '}] {item.title}"
        + (f" ({item.due_on})" if item.due_on else "")
        for item in project.milestones
    ]
    log = [f"### {entry.title}\n\n{entry.details}" for entry in reversed(project.log[:8])]
    results = (
        "\n".join(f"- {title}" for title in completed)
        or "Add a completed milestone or measured result."
    )
    plan = "\n".join(schedule) or "Add the planned milestones and what each one verifies."
    parts = [f"# {project.title}", project.objective]
    if kind == "portfolio":
        parts.extend(["## Results", results])
        if project.log:
            entry = project.log[0]
            parts.extend(["## Project evidence", f"**{entry.title}**\n\n{entry.details}"])
    elif kind == "blog":
        parts.extend(["## What I tried", *(log or [plan]), "## What I finished", results])
    elif kind == "writeup":
        parts.extend(["## Validation plan", plan, "## Observed results", results, *log])
    else:
        parts.extend(["## Project plan", plan])
        if log:
            parts.extend(["## Build log", *log])
    return "\n\n".join(parts)[:15999].strip() + "\n"


class Skills:
    def __init__(self, store: Database, broker: DataBroker | None):
        self.store = store
        self.broker = broker
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS development_skills (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, folded TEXT NOT NULL UNIQUE,
                    level INTEGER NOT NULL, updated REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS development_evidence (
                    id INTEGER PRIMARY KEY, skill_id INTEGER NOT NULL, data TEXT NOT NULL, added REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS lab_projects (
                    id INTEGER PRIMARY KEY, data TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 0, source_ref TEXT UNIQUE
                );
                CREATE TABLE IF NOT EXISTS lab_milestones (
                    id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, title TEXT NOT NULL, due_on TEXT,
                    done INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS lab_log (
                    id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, title TEXT NOT NULL, details TEXT NOT NULL,
                    added REAL NOT NULL
                );
            """)

    def save_skill(self, owner: str, value: SkillDraft, now: datetime) -> int:
        with self.store.connect() as db:
            row = db.execute(
                """
                INSERT INTO development_skills (name,folded,level,updated) VALUES (?,?,?,?)
                ON CONFLICT(folded) DO UPDATE SET level=excluded.level,updated=excluded.updated RETURNING id
                """,
                (value.name, value.name.casefold(), value.level, now.timestamp()),
            ).fetchone()
            identifier = int(row["id"])
            recorded(db, owner, "skill_progress", identifier)
            return identifier

    def add_evidence(self, owner: str, skill_id: int, value: EvidenceDraft, now: datetime) -> int:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute(
                "SELECT 1 FROM development_skills WHERE id=?", (skill_id,)
            ).fetchone():
                raise DevelopmentError("The skill was not found.")
            if value.project_id is not None:
                self.project_row(db, value.project_id)
            row = db.execute(
                "INSERT INTO development_evidence (skill_id,data,added) VALUES (?,?,?) RETURNING id",
                (skill_id, value.model_dump_json(), now.timestamp()),
            ).fetchone()
            identifier = int(row["id"])
            recorded(db, owner, "skill_evidence_added", identifier)
            return identifier

    def all(self) -> list[Skill]:
        by_skill: dict[int, list[Evidence]] = {}
        with self.store.connect() as db:
            for row in db.execute("SELECT * FROM development_evidence ORDER BY id DESC"):
                collection = by_skill.setdefault(row["skill_id"], [])
                if len(collection) < 40:
                    collection.append(
                        Evidence(
                            **EvidenceDraft.model_validate_json(row["data"]).model_dump(),
                            id=row["id"],
                            added=row["added"],
                        )
                    )
            return [
                Skill(
                    id=row["id"],
                    name=row["name"],
                    level=row["level"],
                    updated=row["updated"],
                    evidence=by_skill.get(row["id"], []),
                )
                for row in db.execute("SELECT * FROM development_skills ORDER BY folded LIMIT 160")
            ]

    def gaps(self, track: Track, skills: list[Skill] | None = None) -> list[Gap]:
        levels = {item.name.casefold(): item for item in (self.all() if skills is None else skills)}
        output = []
        for name, target in REQUIREMENTS[track]:
            skill = levels.get(name.casefold())
            output.append(
                Gap(
                    name=name,
                    current=skill.level if skill else 0,
                    target=target,
                    evidence_count=len(skill.evidence) if skill else 0,
                )
            )
        return output

    @staticmethod
    def project_row(db: Connection, identifier: int) -> Row:
        row: Row | None = db.execute(
            "SELECT * FROM lab_projects WHERE id=?", (identifier,)
        ).fetchone()
        if row is None:
            raise DevelopmentError("The lab project was not found.")
        return row

    def projects(self) -> list[tuple[int, ProjectDraft]]:
        with self.store.connect() as db:
            return [
                (int(row["id"]), ProjectDraft.model_validate_json(row["data"]))
                for row in db.execute("SELECT id,data FROM lab_projects ORDER BY id DESC LIMIT 100")
            ]

    def project(self, identifier: int) -> Project:
        with self.store.connect() as db:
            row = self.project_row(db, identifier)
            milestones = [
                Milestone.model_validate({**dict(item), "done": bool(item["done"])})
                for item in db.execute(
                    "SELECT id,title,due_on,done FROM lab_milestones WHERE project_id=? ORDER BY id LIMIT 100",
                    (identifier,),
                )
            ]
            log = [
                LogEntry.model_validate(dict(item))
                for item in db.execute(
                    "SELECT id,title,details,added FROM lab_log WHERE project_id=? ORDER BY id DESC LIMIT 80",
                    (identifier,),
                )
            ]
        return Project(
            **ProjectDraft.model_validate_json(row["data"]).model_dump(),
            id=identifier,
            created=row["created"],
            updated=row["updated"],
            revision=row["revision"],
            milestones=milestones,
            log=log,
        )

    def create_project(
        self,
        owner: str,
        value: ProjectDraft,
        now: datetime,
        source_ref: str | None = None,
    ) -> int:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if source_ref:
                duplicate = db.execute(
                    "SELECT id FROM lab_projects WHERE source_ref=?", (source_ref,)
                ).fetchone()
                if duplicate is not None:
                    return int(duplicate["id"])
            row = db.execute(
                "INSERT INTO lab_projects (data,created,updated,source_ref) VALUES (?,?,?,?) RETURNING id",
                (value.model_dump_json(), now.timestamp(), now.timestamp(), source_ref),
            ).fetchone()
            identifier = int(row["id"])
            recorded(db, owner, "lab_project_created", identifier)
            return identifier

    def update_project(
        self, owner: str, identifier: int, value: ProjectEdit, now: datetime
    ) -> None:
        with self.store.connect() as db:
            updated = db.execute(
                "UPDATE lab_projects SET data=?,updated=?,revision=revision+1 WHERE id=? AND revision=?",
                (value.project.model_dump_json(), now.timestamp(), identifier, value.revision),
            )
            if updated.rowcount == 0:
                raise DevelopmentError("Refresh this project before saving changes.")
            recorded(db, owner, "lab_project_updated", identifier)

    def import_project(self, owner: str, value: ProjectFromNote, now: datetime) -> int:
        note = self.source(value.kind, value.id)
        return self.create_project(
            owner,
            ProjectDraft(title=note.title, category=value.category, objective=note.text[:4000]),
            now,
            f"{value.kind}:{value.id}",
        )

    def add_milestone(self, owner: str, identifier: int, value: MilestoneDraft) -> int:
        with self.store.connect() as db:
            self.project_row(db, identifier)
            row = db.execute(
                "INSERT INTO lab_milestones (project_id,title,due_on) VALUES (?,?,?) RETURNING id",
                (identifier, value.title, value.due_on.isoformat() if value.due_on else None),
            ).fetchone()
            milestone = int(row["id"])
            recorded(db, owner, "lab_milestone_added", milestone)
            return milestone

    def finish(self, owner: str, project_id: int, milestone_id: int, value: MilestoneEdit) -> None:
        with self.store.connect() as db:
            result = db.execute(
                "UPDATE lab_milestones SET done=? WHERE project_id=? AND id=?",
                (value.done, project_id, milestone_id),
            )
            if result.rowcount == 0:
                raise DevelopmentError("The milestone was not found for this project.")
            recorded(db, owner, "lab_milestone_updated", milestone_id)

    def add_log(self, owner: str, identifier: int, value: LogDraft, now: datetime) -> int:
        with self.store.connect() as db:
            self.project_row(db, identifier)
            row = db.execute(
                "INSERT INTO lab_log (project_id,title,details,added) VALUES (?,?,?,?) RETURNING id",
                (identifier, value.title, value.details, now.timestamp()),
            ).fetchone()
            entry = int(row["id"])
            recorded(db, owner, "lab_log_saved", entry)
            return entry

    def materials(self) -> list[LearningSource]:
        notes = [
            LearningSource(
                id=item.id,
                kind="note",
                title=item.payload.title,
                text=item.payload.text,
                source=item.source,
            )
            for item in snapshots(self.broker, "note", Note, limit=35)
        ]
        documents = [
            LearningSource(
                id=item.id,
                kind="document",
                title=item.payload.title,
                text=item.payload.text[:16000],
                source=item.source,
            )
            for item in snapshots(self.broker, "document", Document, limit=35)
        ]
        return sorted(notes + documents, key=lambda item: item.source.observed_at, reverse=True)

    def source(self, kind: NoteKind, identifier: UUID) -> LearningSource:
        if kind == "note":
            note = editable_snapshot(snapshots(self.broker, "note", Note, limit=35), identifier)
            return LearningSource(
                id=note.id,
                kind=kind,
                title=note.payload.title,
                text=note.payload.text,
                source=note.source,
            )
        document = editable_snapshot(
            snapshots(self.broker, "document", Document, limit=35), identifier
        )
        return LearningSource(
            id=document.id,
            kind=kind,
            title=document.payload.title,
            text=document.payload.text[:16000],
            source=document.source,
        )

    def coursework(self) -> list[Snapshot[Assignment]]:
        return snapshots(self.broker, "assignment", Assignment, limit=25)
