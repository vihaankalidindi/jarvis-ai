"""Triage the capture inbox and search owned workspace records."""

import re
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from . import audit
from .federation.broker import DataBroker, Database
from .federation.privacy import SensitiveData
from .federation.schemas import Contract, EmailSummary, Label, RecordFilter, Summary
from .federation.source import Source
from .goals import ActionDraft, Goals, Objective, PlanningError
from .permissions import Permission

Category = Literal["goal", "task", "note", "idea"]
Reference = Annotated[
    str, StringConstraints(pattern=r"^(local:[1-9][0-9]{0,18}|(note|task|idea):[a-f0-9-]{36})$")
]
SearchKind = Literal["all", "note", "document", "conversation"]
PREFIX = re.compile(r"^(goal|task|todo|to-do|note|idea)\s*[:\-]\s*", re.I)
INTENT: tuple[tuple[Category, re.Pattern[str]], ...] = (
    ("goal", re.compile(r"^(?:my goal is|i want to|aim to|objective\b)", re.I)),
    ("idea", re.compile(r"^(?:what if|idea for|consider|brainstorm|maybe\b)", re.I)),
    (
        "task",
        re.compile(
            r"^(?:remind me|i need to|remember to|send|finish|schedule|draft|review|apply|book|buy|call|email|submit)\b",
            re.I,
        ),
    ),
)


def triage(text: str, default: Category = "note") -> tuple[Category, str]:
    match = PREFIX.match(text)
    if match:
        kinds: dict[str, Category] = {
            "goal": "goal",
            "task": "task",
            "todo": "task",
            "to-do": "task",
            "note": "note",
            "idea": "idea",
        }
        return kinds[match[1].lower()], text[match.end() :].strip() or text
    if default == "note":
        for category, pattern in INTENT:
            if pattern.match(text):
                return category, text
    return default, text


class InboxEntry(Contract):
    reference: Reference
    title: Label
    text: Summary
    suggested: Category
    source: Source
    due_on: date | None = None


class FileEntry(Contract):
    reference: Reference


class FileNote(FileEntry):
    kind: Literal["note", "idea"]
    title: Label


class FileAction(FileEntry):
    kind: Literal["task"]
    action: ActionDraft


class FileGoal(FileEntry):
    kind: Literal["goal"]
    goal: Objective


Filing = Annotated[FileNote | FileAction | FileGoal, Field(discriminator="kind")]


class Search(Contract):
    query: Label
    kind: SearchKind = "all"


class Match(Contract):
    id: str
    title: str
    excerpt: str
    kind: Literal["note", "document", "conversation"]
    source: Source


class Mail(EmailSummary):
    id: UUID
    source: Source


class ReplyInstructions(Contract):
    email_id: UUID
    points: Summary


class ReplyDraft(Contract):
    email_id: UUID
    text: Summary


def excerpt(body: str, terms: list[str], limit: int = 520) -> str:
    found = [match.start() for term in terms if (match := re.search(re.escape(term), body, re.I))]
    start = max(0, min(found, default=0) - 120)
    finish = start + limit
    return ("…" if start else "") + body[start:finish].strip() + ("…" if finish < len(body) else "")


class CaptureInbox:
    def __init__(self, store: Database, broker: DataBroker | None):
        self.store = store
        self.broker = broker
        with store.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS capture_filed (
                    reference TEXT PRIMARY KEY, kind TEXT NOT NULL, record_id INTEGER NOT NULL
                )
            """)

    def filed(self) -> set[str]:
        with self.store.connect() as db:
            return {row["reference"] for row in db.execute("SELECT reference FROM capture_filed")}

    def local_entries(self, now: datetime, reference: str | None = None) -> list[InboxEntry]:
        identifier = int(reference.removeprefix("local:")) if reference else None
        if identifier is not None and identifier > 2**63 - 1:
            return []
        with self.store.connect() as db:
            rows = db.execute(
                """
                SELECT n.* FROM dashboard_captures c JOIN notes n ON n.id=c.note_id
                WHERE (? IS NULL OR n.id=?)
                  AND (? IS NOT NULL OR 'local:' || n.id NOT IN (SELECT reference FROM capture_filed))
                ORDER BY n.id DESC LIMIT 60
                """,
                (identifier, identifier, identifier),
            )
            entries = []
            for row in rows:
                category, title = triage(row["body"])
                entries.append(
                    InboxEntry(
                        reference=f"local:{row['id']}",
                        title=title.splitlines()[0][:240].strip(),
                        text=row["body"],
                        suggested=category,
                        source=Source.local(row["at"], now),
                    )
                )
            return entries

    def imported_entries(self, now: datetime, reference: str | None = None) -> list[InboxEntry]:
        if self.broker is None:
            return []
        filed = self.filed() if reference is None else set()
        entries = []
        kinds: tuple[Category, ...] = ("note", "task", "idea")
        for kind in kinds:
            if reference and not reference.startswith(f"{kind}:"):
                continue
            for record in self.broker.read(kind, RecordFilter(), limit=600):
                key = f"{kind}:{record['id']}"
                if key in filed or (reference and reference != key):
                    continue
                payload = record["payload"]
                if payload.get("status") == "done":
                    continue
                text = (
                    payload.get("text")
                    or payload.get("summary")
                    or payload.get("details")
                    or payload["title"]
                )
                category, _ = triage(text, kind)
                due_at = payload.get("due_at")
                entries.append(
                    InboxEntry(
                        reference=key,
                        title=payload["title"],
                        text=text,
                        suggested=category,
                        source=Source.imported(record),
                        due_on=datetime.fromisoformat(due_at).astimezone(now.tzinfo).date()
                        if due_at
                        else None,
                    )
                )
        return entries

    def entries(self, now: datetime) -> list[InboxEntry]:
        return sorted(
            self.local_entries(now) + self.imported_entries(now),
            key=lambda item: item.source.observed_at,
            reverse=True,
        )[:60]

    def file(self, owner: str, value: Filing, now: datetime) -> int:
        with self.store.connect() as db:
            existing = db.execute(
                "SELECT * FROM capture_filed WHERE reference=?", (value.reference,)
            ).fetchone()
        if existing:
            raise PlanningError("This item has already been filed. Refresh the inbox.")
        entries = (
            self.local_entries(now, value.reference)
            if value.reference.startswith("local:")
            else self.imported_entries(now, value.reference)
        )
        if not entries:
            raise PlanningError("This inbox item is unavailable. Refresh the inbox.")
        entry = entries[0]
        if entry.source.conflict:
            raise PlanningError("Resolve the source conflict before filing this item.")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute(
                "SELECT 1 FROM capture_filed WHERE reference=?", (value.reference,)
            ).fetchone():
                raise PlanningError("This item has already been filed. Refresh the inbox.")
            if isinstance(value, FileGoal):
                identifier = Goals.insert_goal(db, owner, value.goal, now)
            elif isinstance(value, FileAction):
                action = value.action
                if action.details is None:
                    action = action.model_copy(update={"details": entry.text})
                identifier = Goals.insert_action(db, owner, action, now)
            else:
                title = f"Idea · {value.title}" if value.kind == "idea" else value.title
                if value.reference.startswith("local:"):
                    identifier = int(value.reference.removeprefix("local:"))
                    db.execute("UPDATE notes SET title=? WHERE id=?", (title, identifier))
                else:
                    row = db.execute(
                        "INSERT INTO notes (at,title,body) VALUES (?,?,?) RETURNING id",
                        (now.timestamp(), title, entry.text),
                    ).fetchone()
                    identifier = int(row["id"])
            db.execute(
                "INSERT INTO capture_filed VALUES (?,?,?)",
                (value.reference, value.kind, identifier),
            )
            audit.append(
                db,
                owner,
                "capture_filed",
                "completed",
                f"{value.kind} {identifier}",
                Permission.DRAFT,
            )
            return identifier

    def search(self, value: Search, now: datetime) -> list[Match]:
        terms = value.query.split()
        if len(terms) > 8:
            raise PlanningError("Search with up to eight words.")
        expressions = " AND ".join("instr(casefold(title || ' ' || body), ?) > 0" for _ in terms)
        limits = (value.kind, value.kind, *(term.casefold() for term in terms))
        with self.store.connect() as db:
            db.create_function("casefold", 1, str.casefold, deterministic=True)
            memory = ""
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='memories'").fetchone():
                memory = """
                    UNION ALL SELECT 'memory-' || id, updated, COALESCE(project, 'Saved memory'), text,
                        CASE WHEN kind='document' THEN 'document' ELSE 'note' END
                    FROM memories WHERE kind IN ('note', 'document')
                """
            rows = db.execute(
                f"""
                WITH searchable(id,at,title,body,kind) AS (
                    SELECT 'note-' || id, at, title, body, 'note' FROM notes
                    UNION ALL SELECT 'turn-' || id, at,
                        CASE WHEN role='user' THEN 'Your message' ELSE 'Jarvis reply' END,
                        content, 'conversation' FROM messages {memory}
                )
                SELECT * FROM searchable WHERE (?='all' OR kind=?) AND {expressions}
                ORDER BY at DESC LIMIT 35
                """,
                limits,
            )
            results = [
                Match(
                    id=row["id"],
                    title=row["title"],
                    kind=row["kind"],
                    excerpt=excerpt(row["body"], terms),
                    source=Source.local(row["at"], now),
                )
                for row in rows
            ]
        if self.broker is not None:
            kinds: tuple[Literal["note", "document"], ...] = ("note", "document")
            try:
                filters = RecordFilter(keywords=terms)
                imported = [
                    (kind, record)
                    for kind in kinds
                    if value.kind in ("all", kind)
                    for record in self.broker.read(kind, filters, limit=35)
                ]
            except SensitiveData as exc:
                raise PlanningError(
                    "Search with words that contain no credentials or account numbers."
                ) from exc
            for kind, record in imported:
                payload = record["payload"]
                searchable = (payload["title"] + " " + payload["text"]).casefold()
                if any(term.casefold() not in searchable for term in terms):
                    continue
                results.append(
                    Match(
                        id=record["id"],
                        title=payload["title"],
                        kind=kind,
                        excerpt=excerpt(payload["text"], terms),
                        source=Source.imported(record),
                    )
                )
        return sorted(results, key=lambda result: result.source.observed_at, reverse=True)[:35]

    def mail(self, *, remember: bool = False) -> list[Mail]:
        if self.broker is None:
            return []
        records = self.broker.read("email_summary", RecordFilter(), limit=60, remember=remember)
        return sorted(
            (
                Mail(id=record["id"], source=Source.imported(record), **record["payload"])
                for record in records
            ),
            key=lambda message: message.received_at,
            reverse=True,
        )

    def message(self, email_id: UUID) -> Mail:
        message = next((message for message in self.mail() if message.id == email_id), None)
        if message is None:
            raise PlanningError("This email summary is unavailable. Refresh the email list.")
        if not message.source.current:
            raise PlanningError("Refresh this email summary before drafting a reply.")
        return message

    def save_reply(self, owner: str, value: ReplyDraft, now: datetime) -> int:
        message = self.message(value.email_id)
        with self.store.connect() as db:
            row = db.execute(
                "INSERT INTO notes (at,title,body) VALUES (?,?,?) RETURNING id",
                (now.timestamp(), f"Draft reply · {message.subject}", value.text),
            ).fetchone()
            identifier = int(row["id"])
            audit.append(
                db, owner, "email_draft_saved", "completed", str(identifier), Permission.DRAFT
            )
            return identifier
