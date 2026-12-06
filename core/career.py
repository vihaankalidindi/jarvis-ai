"""Owner-managed applications, deadlines, and imported career evidence."""

import re
from collections import Counter
from datetime import date, datetime
from sqlite3 import Connection, Row
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, StringConstraints, field_validator

from .development import (
    Body,
    DevelopmentError,
    Key,
    Keywords,
    Revision,
    Snapshot,
    editable_snapshot,
    recorded,
    snapshots,
)
from .federation.broker import DataBroker, Database, hash_key
from .federation.privacy import canonical
from .federation.schemas import (
    ApplicationStatus,
    CareerDeadline,
    Contract,
    EmailSummary,
    JobPosting,
    Label,
    Summary,
    public_url,
)
from .federation.source import Source

Stage = Literal["researching", "applied", "interviewing", "offer", "rejected", "withdrawn"]
IntakeKind = Literal["application_status", "email_summary"]
MaterialKind = Literal["resume", "cover_letter"]
EmptyText = Annotated[str, StringConstraints(strict=True, max_length=12000)]


class RoleDraft(Contract):
    organization: Label
    title: Label
    stage: Stage = "researching"
    url: Label | None = None
    location: Label | None = None
    contact: Label | None = None
    notes: Summary | None = None
    description: EmptyText = ""
    applied_on: date | None = None
    due_at: AwareDatetime | None = None

    _url = field_validator("url")(public_url)


class Role(RoleDraft):
    id: Key
    created: float
    updated: float
    revision: Revision
    follow_up_at: float | None


class RoleEdit(Contract):
    role: RoleDraft
    revision: Revision


class StageEvent(Contract):
    stage: Stage
    at: float
    source: Label
    reference: UUID | None


class Intake(Contract):
    id: UUID


class EvidenceChange(Intake):
    kind: IntakeKind
    role_id: Key
    revision: Revision


class FollowUp(Contract):
    at: AwareDatetime


class MaterialRequest(Contract):
    kind: MaterialKind
    evidence: Body


class MaterialDraft(Contract):
    kind: MaterialKind
    text: Body


class ScheduleItem(CareerDeadline):
    id: str
    fingerprint: str
    source: Source
    verified_at: float | None = None
    verification_state: Literal["confirmed", "check_source"] = "check_source"


class DeadlineCheck(Contract):
    id: Annotated[
        str,
        StringConstraints(pattern=r"^(local|job_posting|role|career_deadline):[0-9a-f-]{1,36}$"),
    ]
    fingerprint: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class MailUpdate(Snapshot[EmailSummary]):
    suggested_stage: Stage | None


class RoleEvidence(Contract):
    history: list[StageEvent]
    updates: list[Snapshot[ApplicationStatus]]
    mail: list[MailUpdate]


def application_stage(value: ApplicationStatus) -> Stage:
    return "researching" if value.status == "interested" else value.status


EMAIL_STAGES: dict[Stage, str] = {
    "rejected": r"\b(?:not moving forward|not selected|application was declined|rejection notice)\b",
    "interviewing": r"\b(?:interview invitation|invited (?:you )?to interview|schedule an interview)\b",
    "offer": r"\b(?:written offer|offer letter|offered you the role)\b",
    "applied": r"\b(?:application received|received your application|application confirmation)\b",
}


def mail_stage(message: EmailSummary) -> Stage | None:
    content = f"{message.subject}\n{message.summary}"
    matches = [
        stage for stage, pattern in EMAIL_STAGES.items() if re.search(pattern, content, re.I)
    ]
    return matches[0] if len(matches) == 1 else None


WORD = re.compile(r"[A-Za-z][A-Za-z0-9+#.-]+")
STOP = frozenset(
    """
    about able all also and are can come could company day diverse each employee for from have has
    help how into its job make more must new one our out people position provide related required
    requirements role should some than that the their them they this through time team use was
    what when where who will with work would you your years apply experience including looking
    join opportunity equal based strong internship intern preferred skills benefits
""".split()
)
PHRASES = (
    "access review",
    "incident response",
    "risk assessment",
    "least privilege",
    "risk register",
    "security monitoring",
    "cloud security",
    "network security",
    "identity management",
    "project management",
    "risk management",
    "security operations",
    "audit evidence",
)


def words(text: str) -> list[str]:
    return [value.casefold().rstrip(".-") for value in WORD.findall(text)]


def keyword_match(posting: str, evidence: str) -> Keywords:
    terms = words(posting)
    normalized = " " + " ".join(terms) + " "
    phrases = [phrase for phrase in PHRASES if f" {phrase} " in normalized]
    excluded = {word for phrase in phrases for word in phrase.split()}
    frequencies = Counter(term for term in terms if term not in STOP | excluded and len(term) >= 2)
    selected = phrases + [
        term for term, _ in sorted(frequencies.items(), key=lambda item: (-item[1], item[0]))
    ]
    relevant = selected[:18]
    existing = " " + " ".join(words(evidence)) + " "
    return Keywords(
        matched=[term for term in relevant if f" {term} " in existing],
        missing=[term for term in relevant if f" {term} " not in existing],
    )


class Career:
    def __init__(self, store: Database, broker: DataBroker | None):
        self.store = store
        self.broker = broker
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS career_roles (
                    id INTEGER PRIMARY KEY, data TEXT NOT NULL, created REAL NOT NULL,
                    updated REAL NOT NULL, revision INTEGER NOT NULL DEFAULT 0, alarm_id INTEGER
                );
                CREATE TABLE IF NOT EXISTS career_stage_events (
                    id INTEGER PRIMARY KEY, role_id INTEGER NOT NULL, stage TEXT NOT NULL,
                    at REAL NOT NULL, source TEXT NOT NULL, record_id TEXT
                );
                CREATE INDEX IF NOT EXISTS career_stage_history ON career_stage_events(role_id, id);
                CREATE TABLE IF NOT EXISTS career_imports (
                    record_id TEXT PRIMARY KEY, role_id INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS career_deadlines (
                    id INTEGER PRIMARY KEY, data TEXT NOT NULL, created REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS career_checks (
                    fingerprint TEXT PRIMARY KEY, checked_at REAL NOT NULL
                );
            """)

    @staticmethod
    def unpack(row: Row) -> Role:
        return Role.model_validate(
            {
                **RoleDraft.model_validate_json(row["data"]).model_dump(),
                "id": row["id"],
                "created": row["created"],
                "updated": row["updated"],
                "revision": row["revision"],
                "follow_up_at": row["follow_up_at"],
            }
        )

    def role(self, identifier: int, db: Connection | None = None) -> Role:
        if db is None:
            with self.store.connect() as db:
                return self.role(identifier, db)
        row = db.execute(
            """
            SELECT career_roles.*, alarms.due AS follow_up_at FROM career_roles
            LEFT JOIN alarms ON alarms.id=career_roles.alarm_id WHERE career_roles.id=?
            """,
            (identifier,),
        ).fetchone()
        if row is None:
            raise DevelopmentError("The application was not found.")
        return self.unpack(row)

    def roles(self) -> list[Role]:
        with self.store.connect() as db:
            rows = db.execute("""
                SELECT career_roles.*, alarms.due AS follow_up_at FROM career_roles
                LEFT JOIN alarms ON alarms.id=career_roles.alarm_id ORDER BY career_roles.updated DESC LIMIT 200
            """)
            return [self.unpack(row) for row in rows]

    @staticmethod
    def stage_event(
        db: Connection,
        identifier: int,
        stage: Stage,
        now: datetime,
        source: str,
        reference: str | None = None,
    ) -> None:
        db.execute(
            "INSERT INTO career_stage_events (role_id,stage,at,source,record_id) VALUES (?,?,?,?,?)",
            (identifier, stage, now.timestamp(), source, reference),
        )

    def insert(
        self,
        db: Connection,
        owner: str,
        draft: RoleDraft,
        now: datetime,
        source: str = "Jarvis",
        reference: str | None = None,
    ) -> int:
        row = db.execute(
            "INSERT INTO career_roles (data,created,updated) VALUES (?,?,?) RETURNING id",
            (draft.model_dump_json(), now.timestamp(), now.timestamp()),
        ).fetchone()
        identifier = int(row["id"])
        self.stage_event(db, identifier, draft.stage, now, source, reference)
        recorded(db, owner, "career_role_saved", identifier)
        return identifier

    def create(self, owner: str, draft: RoleDraft, now: datetime) -> int:
        with self.store.connect() as db:
            return self.insert(db, owner, draft, now)

    def change(
        self,
        db: Connection,
        owner: str,
        role: Role,
        value: RoleEdit,
        now: datetime,
        *,
        source: str = "Jarvis",
        reference: str | None = None,
    ) -> None:
        if role.revision != value.revision:
            raise DevelopmentError("This application changed. Refresh it before saving.")
        db.execute(
            "UPDATE career_roles SET data=?,updated=?,revision=revision+1 WHERE id=?",
            (value.role.model_dump_json(), now.timestamp(), role.id),
        )
        if role.stage != value.role.stage:
            self.stage_event(db, role.id, value.role.stage, now, source, reference)
        recorded(db, owner, "career_role_updated", role.id)

    def update(self, owner: str, identifier: int, value: RoleEdit, now: datetime) -> None:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.change(db, owner, self.role(identifier, db), value, now)

    def postings(self) -> list[Snapshot[JobPosting]]:
        return snapshots(self.broker, "job_posting", JobPosting, remember=True)

    def import_posting(self, owner: str, reference: UUID, now: datetime) -> int:
        key = str(reference)
        with self.store.connect() as db:
            existing = db.execute(
                "SELECT role_id FROM career_imports WHERE record_id=?", (key,)
            ).fetchone()
            if existing is not None:
                return int(existing["role_id"])
        record = editable_snapshot(self.postings(), reference)
        value = record.payload
        identity = "posting:" + hash_key(
            canonical(
                [
                    value.organization.casefold(),
                    value.title.casefold(),
                    value.url,
                ]
            ).decode()
        )
        draft = RoleDraft(
            organization=value.organization,
            title=value.title,
            url=value.url,
            location=value.location,
            description=value.summary or "",
            due_at=value.due_at,
        )
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT role_id FROM career_imports WHERE record_id IN (?,?) LIMIT 1",
                (key, identity),
            ).fetchone()
            if existing is not None:
                db.execute(
                    "INSERT OR IGNORE INTO career_imports VALUES (?,?)", (key, existing["role_id"])
                )
                return int(existing["role_id"])
            identifier = self.insert(db, owner, draft, now, record.source.name, key)
            db.executemany(
                "INSERT INTO career_imports VALUES (?,?)",
                [(key, identifier), (identity, identifier)],
            )
            return identifier

    def evidence(self, role: Role) -> RoleEvidence:
        match = (role.organization.casefold(), role.title.casefold())
        updates = [
            item
            for item in snapshots(self.broker, "application_status", ApplicationStatus)
            if (item.payload.organization.casefold(), item.payload.title.casefold()) == match
        ]
        mail = [
            MailUpdate(
                id=item.id,
                payload=item.payload,
                source=item.source,
                suggested_stage=mail_stage(item.payload),
            )
            for item in snapshots(self.broker, "email_summary", EmailSummary)
            if all(
                word in (item.payload.subject + " " + item.payload.summary).casefold()
                for word in match
            )
        ]
        with self.store.connect() as db:
            history = [
                StageEvent.model_validate(dict(row))
                for row in db.execute(
                    "SELECT stage,at,source,record_id AS reference FROM career_stage_events WHERE role_id=? ORDER BY id DESC LIMIT 50",
                    (role.id,),
                )
            ]
        return RoleEvidence(history=history, updates=updates, mail=mail)

    def use_evidence(self, owner: str, value: EvidenceChange, now: datetime) -> None:
        role = self.role(value.role_id)
        if role.revision != value.revision:
            raise DevelopmentError("This application changed. Refresh it before saving.")
        evidence = self.evidence(role)
        stage: Stage | None = None
        source: Source | None = None
        event_at: datetime | None = None
        if value.kind == "application_status":
            update = next((item for item in evidence.updates if item.id == value.id), None)
            if update is not None:
                stage, source, event_at = (
                    application_stage(update.payload),
                    update.source,
                    update.payload.updated_at,
                )
        elif value.kind == "email_summary":
            mail = next((item for item in evidence.mail if item.id == value.id), None)
            if mail is not None:
                stage, source, event_at = (
                    mail.suggested_stage,
                    mail.source,
                    mail.payload.received_at,
                )
        if stage is None or source is None or event_at is None or not source.current:
            raise DevelopmentError("Choose a current, unambiguous status update.")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = self.role(value.role_id, db)
            if current.revision != value.revision:
                raise DevelopmentError("This application changed. Refresh it before saving.")
            already_used = db.execute(
                "SELECT 1 FROM career_stage_events WHERE role_id=? AND record_id=?",
                (current.id, str(value.id)),
            ).fetchone()
            if current.stage == stage or already_used:
                return
            draft = RoleDraft.model_validate(
                current.model_dump(include=set(RoleDraft.model_fields))
            )
            draft.stage = stage
            if stage == "applied" and draft.applied_on is None:
                draft.applied_on = event_at.date()
            self.change(
                db,
                owner,
                current,
                RoleEdit(role=draft, revision=value.revision),
                now,
                source=source.name,
                reference=str(value.id),
            )

    def follow_up(self, owner: str, identifier: int, value: FollowUp, now: datetime) -> int:
        if value.at <= now:
            raise DevelopmentError("Choose a future time for the reminder.")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            role = self.role(identifier, db)
            alarm = db.execute(
                "SELECT alarm_id FROM career_roles WHERE id=?",
                (identifier,),
            ).fetchone()["alarm_id"]
            due = value.at.timestamp()
            if alarm is not None and role.follow_up_at == due:
                return int(alarm)
            title = f"Follow up with {role.organization} · {role.title}"
            if (
                alarm is not None
                and role.follow_up_at is not None
                and role.follow_up_at > now.timestamp()
            ):
                db.execute("UPDATE alarms SET due=?,title=? WHERE id=?", (due, title, alarm))
            else:
                alarm = db.execute(
                    "INSERT INTO alarms (due,title,kind) VALUES (?,?,'career_follow_up') RETURNING id",
                    (due, title),
                ).fetchone()["id"]
            db.execute("UPDATE career_roles SET alarm_id=? WHERE id=?", (alarm, identifier))
            recorded(db, owner, "career_follow_up", identifier)
            return int(alarm)

    @staticmethod
    def fingerprint(item: CareerDeadline) -> str:
        return hash_key(
            canonical(
                [
                    item.category,
                    item.title,
                    item.organization,
                    item.due_at.timestamp(),
                    item.url,
                ]
            ).decode()
        )

    def deadlines(
        self,
        now: datetime,
        *,
        roles: list[Role] | None = None,
        postings: list[Snapshot[JobPosting]] | None = None,
    ) -> list[ScheduleItem]:
        rows: list[tuple[str, CareerDeadline, Source]] = []
        with self.store.connect() as db:
            checks = {
                row["fingerprint"]: row["checked_at"]
                for row in db.execute("SELECT * FROM career_checks")
            }
            for row in db.execute("SELECT * FROM career_deadlines ORDER BY id DESC LIMIT 150"):
                rows.append(
                    (
                        f"local:{row['id']}",
                        CareerDeadline.model_validate_json(row["data"]),
                        Source.local(row["created"], now),
                    )
                )
        for item in self.roles() if roles is None else roles:
            if item.url and item.due_at:
                rows.append(
                    (
                        f"role:{item.id}",
                        CareerDeadline(
                            category="application",
                            title=item.title,
                            organization=item.organization,
                            due_at=item.due_at,
                            url=item.url,
                        ),
                        Source.local(item.updated, now),
                    )
                )
        for record in snapshots(self.broker, "career_deadline", CareerDeadline, remember=True):
            rows.append((f"career_deadline:{record.id}", record.payload, record.source))
        for posting in self.postings() if postings is None else postings:
            job = posting.payload
            if job.due_at is not None:
                rows.append(
                    (
                        f"job_posting:{posting.id}",
                        CareerDeadline(
                            category="application",
                            title=job.title,
                            organization=job.organization,
                            due_at=job.due_at,
                            url=job.url,
                        ),
                        posting.source,
                    )
                )
        items: dict[str, ScheduleItem] = {}
        for identifier, value, source in rows:
            fingerprint = self.fingerprint(value)
            checked = checks.get(fingerprint)
            current = items.get(fingerprint)
            if current is not None and (current.source.current or not source.current):
                continue
            items[fingerprint] = ScheduleItem(
                id=identifier,
                fingerprint=fingerprint,
                source=source.model_copy(update={"url": value.url}),
                **value.model_dump(),
                verified_at=checked,
                verification_state="confirmed" if checked and source.current else "check_source",
            )
        return sorted(items.values(), key=lambda item: (item.due_at < now, item.due_at))[:150]

    def add_deadline(self, owner: str, value: CareerDeadline, now: datetime) -> int:
        with self.store.connect() as db:
            row = db.execute(
                "INSERT INTO career_deadlines (data,created) VALUES (?,?) RETURNING id",
                (value.model_dump_json(), now.timestamp()),
            ).fetchone()
            identifier = int(row["id"])
            recorded(db, owner, "career_deadline_added", identifier)
            return identifier

    def verify(self, owner: str, value: DeadlineCheck, now: datetime) -> None:
        item = next((item for item in self.deadlines(now) if item.id == value.id), None)
        if item is None or item.fingerprint != value.fingerprint or not item.source.current:
            raise DevelopmentError(
                "Refresh or resolve this deadline before recording verification."
            )
        with self.store.connect() as db:
            db.execute(
                """
                INSERT INTO career_checks VALUES (?,?)
                ON CONFLICT(fingerprint) DO UPDATE SET checked_at=excluded.checked_at
                """,
                (item.fingerprint, now.timestamp()),
            )
            recorded(db, owner, "career_deadline_checked", item.id)
