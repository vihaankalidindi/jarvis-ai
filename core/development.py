"""Shared snapshots and saved draft versions for career and portfolio work."""

from datetime import datetime
from sqlite3 import Connection
from typing import Annotated, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import Field, StringConstraints

from . import audit
from .federation.broker import DataBroker, Database
from .federation.schemas import Contract, RecordFilter
from .federation.source import Source
from .permissions import Permission

Key = Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)]
Revision = Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)]
Body = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=16000)
]
DraftKind = Literal["resume", "cover_letter", "readme", "writeup", "blog", "portfolio"]
T = TypeVar("T", bound=Contract)


class DevelopmentError(ValueError):
    """A validation error safe to show to the owner."""


class Snapshot(Contract, Generic[T]):
    id: UUID
    payload: T
    source: Source


def snapshots(
    broker: DataBroker | None,
    kind: str,
    schema: type[T],
    *,
    limit: int = 60,
    remember: bool = False,
) -> list[Snapshot[T]]:
    if broker is None:
        return []
    return [
        Snapshot(
            id=record["id"],
            payload=schema.model_validate(record["payload"]),
            source=Source.imported(record),
        )
        for record in broker.read(kind, RecordFilter(), limit=limit, remember=remember)
    ]


def editable_snapshot(records: list[Snapshot[T]], identifier: UUID) -> Snapshot[T]:
    match = next((record for record in records if record.id == identifier), None)
    if match is None:
        raise DevelopmentError("This snapshot is unavailable. Refresh the source.")
    if not match.source.current:
        raise DevelopmentError("Refresh or resolve the source before using this snapshot.")
    return match


def recorded(db: Connection, owner: str, action: str, detail: str | int) -> None:
    audit.append(db, owner, action, "completed", str(detail), Permission.DRAFT)


class Keywords(Contract):
    matched: list[str]
    missing: list[str]


class DraftVersion(Contract):
    id: Key
    subject: Key
    kind: DraftKind
    version: Key
    text: Body
    keywords: Keywords | None
    saved_at: float


class Drafts:
    def __init__(self, store: Database):
        self.store = store
        with store.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS development_drafts (
                    id INTEGER PRIMARY KEY, subject INTEGER NOT NULL, kind TEXT NOT NULL,
                    version INTEGER NOT NULL, text TEXT NOT NULL, keywords TEXT, saved_at REAL NOT NULL,
                    UNIQUE(subject, kind, version)
                )
            """)

    def versions(self, subject: int, kinds: tuple[DraftKind, ...]) -> list[DraftVersion]:
        with self.store.connect() as db:
            markers = ", ".join("?" for _ in kinds)
            rows = db.execute(
                f"SELECT * FROM development_drafts WHERE subject=? AND kind IN ({markers}) ORDER BY id DESC LIMIT 80",
                (subject, *kinds),
            )
            return [
                DraftVersion.model_validate(
                    {
                        **dict(row),
                        "keywords": Keywords.model_validate_json(row["keywords"])
                        if row["keywords"]
                        else None,
                    }
                )
                for row in rows
            ]

    def save(
        self,
        owner: str,
        subject: int,
        kind: DraftKind,
        text: str,
        now: datetime,
        keywords: Keywords | None = None,
    ) -> int:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """
                INSERT INTO development_drafts (subject,kind,version,text,keywords,saved_at)
                SELECT ?,?,COALESCE(MAX(version),0)+1,?,?,? FROM development_drafts
                WHERE subject=? AND kind=? RETURNING id
                """,
                (
                    subject,
                    kind,
                    text,
                    keywords.model_dump_json() if keywords else None,
                    now.timestamp(),
                    subject,
                    kind,
                ),
            ).fetchone()
            identifier = int(row["id"])
            recorded(db, owner, "development_draft_saved", f"{kind} {identifier}")
            return identifier
