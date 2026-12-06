"""Encrypted private Lab records with revision checks and retry-safe saves."""

from datetime import datetime
from typing import Generic, Literal, TypeVar
from uuid import UUID

from .development import DevelopmentError, Revision, recorded
from .federation.broker import Database
from .federation.privacy import Vault, check_sensitive
from .federation.schemas import Contract
from .federation.source import Source

T = TypeVar("T", bound=Contract)
LabKind = Literal[
    "project",
    "experiment",
    "ledger",
    "lead",
    "outreach",
    "watch",
    "contact",
    "followup",
    "event_prep",
]


class LabDraft(Contract, Generic[T]):
    id: UUID
    revision: Revision = 0
    value: T


class LabRecord(LabDraft[T], Generic[T]):
    source: Source


class LabStore:
    def __init__(self, store: Database, vault: Vault):
        self.store = store
        self.vault = vault
        with store.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS lab_records (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL, project TEXT, identity TEXT,
                    revision INTEGER NOT NULL, updated REAL NOT NULL, data BLOB NOT NULL,
                    UNIQUE (kind, identity)
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS lab_kind_project ON lab_records (kind, project, updated)
            """)

    def records(
        self, kind: LabKind, schema: type[T], now: datetime, project: UUID | None = None
    ) -> list[LabRecord[T]]:
        with self.store.connect() as db:
            rows = db.execute(
                """
                SELECT id,revision,updated,data FROM lab_records WHERE kind=? AND project IS ?
                ORDER BY updated DESC, id
                """,
                (kind, str(project) if project else None),
            ).fetchall()
        return [
            LabRecord(
                id=row["id"],
                revision=row["revision"],
                value=schema.model_validate(
                    self.vault.open(row["data"], f"lab:{kind}:{project or ''}:{row['id']}")
                ),
                source=Source.local(row["updated"], now),
            )
            for row in rows
        ]

    def save(
        self,
        owner: str,
        kind: LabKind,
        draft: LabDraft[T],
        now: datetime,
        *,
        project: UUID | None = None,
        identity: str | None = None,
        lead: UUID | None = None,
    ) -> int:
        identifier = str(draft.id)
        parent = str(project) if project else None
        payload = draft.value.model_dump(mode="json")
        check_sensitive(payload)
        context = f"lab:{kind}:{parent or ''}:{identifier}"
        private_identity = self.vault.index(kind, identity) if identity else None
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                parent
                and not db.execute(
                    "SELECT 1 FROM lab_records WHERE id=? AND kind='project'", (parent,)
                ).fetchone()
            ):
                raise DevelopmentError("This income project is unavailable.")
            if (
                lead
                and not db.execute(
                    "SELECT 1 FROM lab_records WHERE id=? AND kind='lead' AND project=?",
                    (str(lead), parent),
                ).fetchone()
            ):
                raise DevelopmentError("Choose a lead from this project.")
            row = db.execute("SELECT * FROM lab_records WHERE id=?", (identifier,)).fetchone()
            if row is not None:
                if row["kind"] != kind or row["project"] != parent:
                    raise DevelopmentError("This record belongs to a different workspace.")
                if self.vault.open(row["data"], context) == payload:
                    return int(row["revision"])
                if row["revision"] != draft.revision:
                    raise DevelopmentError("This record has changed. Refresh before editing it.")
            elif draft.revision:
                raise DevelopmentError("This record is unavailable.")
            if (
                private_identity
                and db.execute(
                    "SELECT 1 FROM lab_records WHERE kind=? AND identity=? AND id<>?",
                    (kind, private_identity, identifier),
                ).fetchone()
            ):
                raise DevelopmentError("This name is already in use.")
            revision = draft.revision + 1
            db.execute(
                """
                INSERT INTO lab_records VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET identity=excluded.identity,
                    revision=excluded.revision, updated=excluded.updated, data=excluded.data
                """,
                (
                    identifier,
                    kind,
                    parent,
                    private_identity,
                    revision,
                    now.timestamp(),
                    self.vault.seal(payload, context),
                ),
            )
            recorded(db, owner, f"lab_{kind}_saved", identifier)
        return revision
