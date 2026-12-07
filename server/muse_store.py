"""Source grants, idempotent ingestion, and encrypted bridge storage."""

import hashlib
import json
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, DecimalException
from sqlite3 import Connection, Row
from time import time
from typing import Any

from pydantic import ValidationError

from core import audit
from core.federation.broker import freshness_time
from core.federation.policy import BridgePolicy
from core.federation.privacy import PayloadLimit, SensitiveData, Vault, canonical, check_sensitive
from core.federation.schemas import Envelope, MONEY_TYPES, SourceKind, SPECS
from core.permissions import Permission

from .dashboard_store import TOKEN, token_digest
from .storage import Store

ERRORS = {
    "invalid_record": "The envelope or payload does not match its schema.",
    "sensitive_data": "Restricted identity data, raw mail, or credentials were detected.",
    "scope": "This source cannot write the requested record type.",
    "replay_changed": "An existing record ID was reused with different contents.",
    "impossible_value": "A price or observation timestamp is outside the accepted range.",
    "version_conflict": "The patch or tombstone does not match this source's current version.",
    "volume_spike": "The source exceeded its allowed record volume.",
    "task_mismatch": "The task is unclaimed, expired, or expecting a different result.",
    "file_invalid": "The file could not be safely parsed in a supported format.",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS bridge_key_check (
    id INTEGER PRIMARY KEY CHECK(id=1), data BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS bridge_sources (
    name TEXT PRIMARY KEY, kind TEXT NOT NULL, writes TEXT NOT NULL, reads TEXT NOT NULL,
    tasks INTEGER NOT NULL, financial_reads INTEGER NOT NULL, token TEXT UNIQUE, paused TEXT,
    resumed REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS bridge_receipts (
    source TEXT NOT NULL, id TEXT NOT NULL, digest TEXT NOT NULL, type TEXT NOT NULL,
    status TEXT NOT NULL, at REAL NOT NULL, observed REAL NOT NULL, provenance BLOB NOT NULL,
    PRIMARY KEY (source,id)
);
CREATE INDEX IF NOT EXISTS bridge_receipts_window ON bridge_receipts(source,at);
CREATE TABLE IF NOT EXISTS bridge_records (
    source TEXT NOT NULL, type TEXT NOT NULL, record_key TEXT NOT NULL, id TEXT NOT NULL,
    observed REAL NOT NULL, fetched REAL NOT NULL, expires REAL NOT NULL,
    deleted INTEGER NOT NULL, data BLOB NOT NULL, PRIMARY KEY(source,type,record_key)
);
CREATE INDEX IF NOT EXISTS bridge_records_type ON bridge_records(type,fetched);
CREATE TABLE IF NOT EXISTS bridge_quarantine (
    id INTEGER PRIMARY KEY, source TEXT NOT NULL, type TEXT, reason TEXT NOT NULL, at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS bridge_quarantine_window ON bridge_quarantine(source,at);
CREATE TABLE IF NOT EXISTS bridge_needs (
    id TEXT PRIMARY KEY, type TEXT NOT NULL, filters BLOB NOT NULL, since REAL NOT NULL,
    pulled REAL
);
CREATE TABLE IF NOT EXISTS bridge_tasks (
    id TEXT PRIMARY KEY, source TEXT NOT NULL, owner TEXT NOT NULL, kind TEXT NOT NULL,
    expected TEXT NOT NULL, instructions BLOB NOT NULL, deadline REAL NOT NULL,
    status TEXT NOT NULL, claim TEXT, result TEXT, created REAL NOT NULL
);
"""
INTERNAL_SOURCES = {
    "manual": "manual",
    "inbox": "file",
    "direct": "jarvis-pull",
    "statements": "file",
}


class BridgeError(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class Rejected(ValueError):
    def __init__(self, reason: str):
        super().__init__(ERRORS[reason])
        self.reason = reason


@dataclass(frozen=True)
class Grant:
    name: str
    kind: SourceKind
    writes: frozenset[str]
    reads: frozenset[str]
    tasks: bool
    financial_reads: bool
    token: str | None
    paused: str | None
    resumed: float

    def can_read(self, record_type: str) -> bool:
        return record_type in self.reads and (
            self.financial_reads or not SPECS[record_type].financial
        )

    @classmethod
    def from_row(cls, row: Row) -> "Grant":
        return cls(
            row["name"],
            row["kind"],
            frozenset(json.loads(row["writes"])),
            frozenset(json.loads(row["reads"])),
            bool(row["tasks"]),
            bool(row["financial_reads"]),
            row["token"],
            row["paused"],
            row["resumed"],
        )


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


class BridgeStore:
    def __init__(
        self,
        store: Store,
        key: bytes,
        policy: BridgePolicy | None = None,
        clock: Callable[[], float] = time,
    ):
        self.store = store
        self.vault = Vault(key)
        self.policy = policy or BridgePolicy()
        self.clock = clock
        with store.connect() as db:
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            marker = db.execute("SELECT data FROM bridge_key_check WHERE id=1").fetchone()
            if marker is None:
                db.execute(
                    "INSERT INTO bridge_key_check VALUES (1,?)",
                    (self.vault.seal(True, "key-check"),),
                )
            else:
                self.vault.open(marker["data"], "key-check")
            db.executemany(
                """
                INSERT INTO bridge_sources VALUES (?,?,?, '[]', 0, 0, NULL, NULL, 0)
                ON CONFLICT(name) DO UPDATE SET writes=excluded.writes
                WHERE bridge_sources.writes<>excluded.writes
            """,
                [
                    (name, kind, json.dumps(sorted(MONEY_TYPES if name == "statements" else SPECS)))
                    for name, kind in INTERNAL_SOURCES.items()
                ],
            )

    @staticmethod
    def load_source(db: Connection, name: str) -> Grant:
        row = db.execute("SELECT * FROM bridge_sources WHERE name=?", (name,)).fetchone()
        if row is None:
            raise BridgeError(404, "Source is unavailable.")
        return Grant.from_row(row)

    def source(self, name: str) -> Grant:
        with self.store.connect() as db:
            return self.load_source(db, name)

    def authorize(self, token: str) -> Grant:
        if not TOKEN.fullmatch(token):
            raise BridgeError(401, "Use an enrolled bridge token.")
        with self.store.connect() as db:
            row = db.execute(
                "SELECT * FROM bridge_sources WHERE token=?",
                (token_digest(token),),
            ).fetchone()
        if row is None:
            raise BridgeError(401, "Use an enrolled bridge token.")
        return Grant.from_row(row)

    def active(self, db: Connection, grant: Grant) -> Grant:
        current = self.load_source(db, grant.name)
        if current.token != grant.token or (
            grant.token is None and grant.name not in INTERNAL_SOURCES
        ):
            raise BridgeError(401, "The source grant was revoked.")
        if current.paused:
            raise BridgeError(423, "This source is paused for review.")
        return current

    def issue(
        self,
        name: str,
        kind: SourceKind,
        writes: set[str],
        reads: set[str],
        *,
        tasks: bool = False,
        financial_reads: bool = False,
        save_token: Callable[[str], None] | None = None,
    ) -> str:
        if (
            name in INTERNAL_SOURCES
            or not name
            or len(name) > 40
            or any(character not in "abcdefghijklmnopqrstuvwxyz0123456789-" for character in name)
        ):
            raise BridgeError(
                422, "Use a source name of up to 40 lowercase letters, digits, or hyphens."
            )
        if not (writes or reads) or (writes | reads) - SPECS.keys():
            raise BridgeError(422, "Specify registered record types for this source.")
        if tasks and (kind != "muse" or not writes):
            raise BridgeError(422, "Task scope requires a Muse source with a result write scope.")
        if any(SPECS[record_type].financial for record_type in reads) and not financial_reads:
            raise BridgeError(422, "Financial reads require a separate explicit grant.")
        token = secrets.token_urlsafe(32)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM bridge_sources WHERE name=?", (name,)).fetchone():
                raise BridgeError(
                    409, "This source already exists. Rotate its token to keep its scopes."
                )
            if save_token is not None:
                save_token(token)
            db.execute(
                "INSERT INTO bridge_sources VALUES (?,?,?,?,?,?,?,NULL,0)",
                (
                    name,
                    kind,
                    json.dumps(sorted(writes)),
                    json.dumps(sorted(reads)),
                    tasks,
                    financial_reads,
                    token_digest(token),
                ),
            )
            audit.append(db, "local", "muse_source", "issued", name, Permission.ACT)
        return token

    def rotate(self, name: str, save_token: Callable[[str], None] | None = None) -> str:
        token = secrets.token_urlsafe(32)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.load_source(db, name)
            if name in INTERNAL_SOURCES:
                raise BridgeError(422, "This is an internal source.")
            if save_token is not None:
                save_token(token)
            db.execute(
                "UPDATE bridge_sources SET token=? WHERE name=?", (token_digest(token), name)
            )
            audit.append(db, "local", "muse_source", "rotated", name, Permission.ACT)
        return token

    def update_permissions(
        self,
        name: str,
        writes: set[str],
        reads: set[str],
        *,
        tasks: bool = False,
        financial_reads: bool = False,
        save_token: Callable[[str], None] | None = None,
    ) -> str:
        if not (writes or reads) or (writes | reads) - SPECS.keys():
            raise BridgeError(422, "Specify registered record types for this source.")
        if any(SPECS[record_type].financial for record_type in reads) and not financial_reads:
            raise BridgeError(422, "Financial reads require a separate explicit grant.")
        token = secrets.token_urlsafe(32)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            grant = self.load_source(db, name)
            if name in INTERNAL_SOURCES:
                raise BridgeError(422, "This is an internal source.")
            if tasks and (grant.kind != "muse" or not writes):
                raise BridgeError(
                    422, "Task scope requires a Muse source with a result write scope."
                )
            if save_token is not None:
                save_token(token)
            db.execute(
                "UPDATE bridge_sources SET writes=?, reads=?, tasks=?, financial_reads=?, token=? WHERE name=?",
                (
                    json.dumps(sorted(writes)),
                    json.dumps(sorted(reads)),
                    tasks,
                    financial_reads,
                    token_digest(token),
                    name,
                ),
            )
            db.execute(
                "UPDATE bridge_tasks SET status='expired' WHERE source=? AND status IN ('pending','queued','claimed')",
                (name,),
            )
            audit.append(db, "local", "muse_source", "permissions_updated", name, Permission.ACT)
        return token

    def revoke(self, name: str) -> None:
        with self.store.connect() as db:
            self.load_source(db, name)
            if name in INTERNAL_SOURCES:
                raise BridgeError(422, "This is an internal source.")
            db.execute("UPDATE bridge_sources SET token=NULL WHERE name=?", (name,))
            db.execute(
                """
                UPDATE bridge_tasks SET status='expired'
                WHERE source=? AND status IN ('pending','queued','claimed')
            """,
                (name,),
            )
            audit.append(db, "local", "muse_source", "revoked", name, Permission.ACT)

    def pause(self, name: str, owner: str) -> None:
        with self.store.connect() as db:
            grant = self.load_source(db, name)
            if name in INTERNAL_SOURCES or grant.token is None:
                raise BridgeError(422, "Choose an enrolled external source.")
            db.execute("UPDATE bridge_sources SET paused='owner' WHERE name=?", (name,))
            audit.append(db, owner, "muse_source", "paused", name, Permission.ACT)

    def resume(self, name: str, owner: str) -> None:
        with self.store.connect() as db:
            self.load_source(db, name)
            db.execute(
                "UPDATE bridge_sources SET paused=NULL,resumed=? WHERE name=?", (self.clock(), name)
            )
            audit.append(db, owner, "muse_source", "resumed", name, Permission.ACT)

    def forget(self, name: str) -> None:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.load_source(db, name)
            for table in ("bridge_records", "bridge_receipts", "bridge_quarantine", "bridge_tasks"):
                db.execute(f"DELETE FROM {table} WHERE source=?", (name,))
            if name not in INTERNAL_SOURCES:
                db.execute("DELETE FROM bridge_sources WHERE name=?", (name,))
            audit.append(db, "local", "muse_source", "forgotten", name, Permission.ACT)

    def reject(
        self, db: Connection, source: str, type_name: str | None, reason: str, now: float
    ) -> dict:
        entry = db.execute(
            "INSERT INTO bridge_quarantine (source,type,reason,at) VALUES (?,?,?,?) RETURNING id",
            (source, type_name, reason, now),
        ).fetchone()
        audit.append(
            db, source, "muse_ingest", "quarantined", f"{entry['id']} {reason}", Permission.DRAFT
        )
        invalid = db.execute(
            "SELECT COUNT(*) FROM bridge_quarantine WHERE source=? AND at>=? AND at>?",
            (
                source,
                now - self.policy.anomaly_window_seconds,
                self.load_source(db, source).resumed,
            ),
        ).fetchone()[0]
        if (
            reason in ("replay_changed", "impossible_value", "volume_spike")
            or invalid >= self.policy.max_window_invalid
        ):
            db.execute(
                "UPDATE bridge_sources SET paused=? WHERE name=? AND paused IS NULL",
                (reason, source),
            )
            audit.append(db, source, "muse_source", "paused", reason, Permission.READ)
        return {"status": "quarantined", "reason": reason, "quarantine_id": entry["id"]}

    def quarantine_file(self, reason: str = "file_invalid") -> dict:
        with self.store.connect() as db:
            return self.reject(db, "inbox", None, reason, self.clock())

    def ingest(self, grant: Grant, items: list[object]) -> list[dict]:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            grant = self.active(db, grant)
            if not grant.writes:
                raise BridgeError(403, "This source has no write scope.")
            results = []
            for raw in items:
                if self.load_source(db, grant.name).paused:
                    results.append({"status": "paused"})
                else:
                    results.append(self.accept(db, grant, raw, self.clock()))
            return results

    def ingest_statement(self, owner: str, items: list[dict[str, object]]) -> dict[str, int]:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            grant = self.active(db, self.load_source(db, "statements"))
            counts = {"accepted": 0, "duplicate": 0, "older": 0}
            for raw in items:
                result = self.accept(db, grant, raw, self.clock(), reviewed_statement=True)
                status = result["status"]
                if status not in counts:
                    raise BridgeError(
                        422, "The reviewed statement could not be saved. Refresh its preview."
                    )
                counts[status] += 1
            audit.append(
                db,
                owner,
                "money_import",
                "completed",
                f"{counts['accepted']} accepted, {counts['duplicate']} duplicate, {counts['older']} older",
                Permission.DRAFT,
            )
            return counts

    def accept(
        self,
        db: Connection,
        grant: Grant,
        raw: object,
        now: float,
        *,
        reviewed_statement: bool = False,
    ) -> dict:
        known_type = None
        if isinstance(raw, dict) and isinstance(raw.get("type"), str) and raw["type"] in SPECS:
            known_type = raw["type"]
        try:
            check_sensitive(raw)
            record = Envelope.model_validate(raw)
            if record.source != grant.kind or record.type not in grant.writes:
                raise Rejected("scope")
            spec = SPECS[record.type]
            if record.domain != spec.domain:
                raise Rejected("invalid_record")
            stamp = record.model_dump(mode="json")
            fingerprint = digest(canonical(stamp))
            event_id = str(record.id)
            receipt = db.execute(
                "SELECT digest FROM bridge_receipts WHERE source=? AND id=?",
                (grant.name, event_id),
            ).fetchone()
            if receipt is not None:
                if receipt["digest"] == fingerprint:
                    return {"status": "duplicate", "id": event_id}
                raise Rejected("replay_changed")
            if not reviewed_statement:
                volume = db.execute(
                    "SELECT COUNT(*) FROM bridge_receipts WHERE source=? AND at>=? AND at>?",
                    (grant.name, now - self.policy.anomaly_window_seconds, grant.resumed),
                ).fetchone()[0]
                if volume >= self.policy.max_window_records:
                    raise Rejected("volume_spike")
            if record.fetched_at.timestamp() > now + 300:
                raise Rejected("impossible_value")
            key = digest(record.dedupe_key.encode())
            prior = db.execute(
                "SELECT * FROM bridge_records WHERE source=? AND type=? AND record_key=?",
                (grant.name, record.type, key),
            ).fetchone()
            payload = self.validated_payload(grant.name, record, prior, now)
            if record.task_id is not None:
                self.result_task(db, grant, record, now)
            observed = record.observed_at.timestamp()
            fetched = min(record.fetched_at.timestamp(), now)
            if (
                reviewed_statement
                and prior is not None
                and not prior["deleted"]
                and prior["observed"] == observed
            ):
                previous = self.vault.open(prior["data"], f"{grant.name}:{prior['id']}")
                if previous["payload"] == payload:
                    return {"status": "duplicate", "id": prior["id"]}
            older = prior is not None and (observed, fetched) < (
                prior["observed"],
                prior["fetched"],
            )
            status = "older" if older else "accepted"
            if not older:
                ttl = min(
                    record.ttl_seconds or self.policy.ttl(record.type), self.policy.ttl(record.type)
                )
                stamp.update(payload=payload, ttl_seconds=ttl)
                sealed = self.vault.seal(stamp, f"{grant.name}:{event_id}")
                db.execute(
                    """
                    INSERT INTO bridge_records VALUES (?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(source,type,record_key) DO UPDATE SET
                    id=excluded.id, observed=excluded.observed, fetched=excluded.fetched,
                    expires=excluded.expires, deleted=excluded.deleted, data=excluded.data
                """,
                    (
                        grant.name,
                        record.type,
                        key,
                        event_id,
                        observed,
                        fetched,
                        freshness_time(record.type, observed, fetched, payload) + ttl,
                        record.operation == "tombstone",
                        sealed,
                    ),
                )
            db.execute(
                "INSERT INTO bridge_receipts VALUES (?,?,?,?,?,?,?,?)",
                (
                    grant.name,
                    event_id,
                    fingerprint,
                    record.type,
                    status,
                    now,
                    observed,
                    self.vault.seal(stamp["provenance"], f"receipt:{grant.name}:{event_id}"),
                ),
            )
            audit.append(
                db, grant.name, "muse_ingest", status, f"{record.type} {event_id}", Permission.DRAFT
            )
            if record.task_id is not None:
                db.execute(
                    "UPDATE bridge_tasks SET status='done',result=? WHERE id=?",
                    (event_id, str(record.task_id)),
                )
                audit.append(
                    db, grant.name, "muse_task", "done", str(record.task_id), Permission.ACT
                )
            return {"status": status, "id": event_id}
        except SensitiveData:
            return self.reject(db, grant.name, known_type, "sensitive_data", now)
        except Rejected as error:
            return self.reject(db, grant.name, known_type, error.reason, now)
        except (ValidationError, PayloadLimit, ValueError, TypeError, OverflowError):
            return self.reject(db, grant.name, known_type, "invalid_record", now)

    def validated_payload(
        self, source: str, record: Envelope, prior: Row | None, now: float
    ) -> dict[str, Any]:
        if record.supersedes is not None and (
            prior is None or str(record.supersedes) != prior["id"]
        ):
            raise Rejected("version_conflict")
        if record.operation == "tombstone":
            return {}
        payload = record.payload
        if record.operation == "patch":
            if prior is None or prior["deleted"] or record.supersedes is None:
                raise Rejected("version_conflict")
            previous = self.vault.open(prior["data"], f"{source}:{prior['id']}")
            payload = {**previous["payload"], **payload}
        if record.type == "price_quote":
            try:
                if Decimal(str(payload.get("price"))) <= 0:
                    raise Rejected("impossible_value")
            except DecimalException:
                pass
        parsed = SPECS[record.type].schema.model_validate(payload)
        for field in ("posted_at", "quoted_at", "received_at", "occurred_at", "measured_at"):
            margin = 0 if field == "posted_at" else 300
            if (
                value := getattr(parsed, field, None)
            ) is not None and value.timestamp() > now + margin:
                raise Rejected("impossible_value")
        return parsed.model_dump(mode="json")

    @staticmethod
    def result_task(db: Connection, grant: Grant, record: Envelope, now: float) -> None:
        task = db.execute(
            """
            SELECT 1 FROM bridge_tasks
            WHERE id=? AND source=? AND status='claimed' AND expected=? AND claim=? AND deadline>?
        """,
            (
                str(record.task_id),
                grant.name,
                record.type,
                digest(str(record.claim_id).encode()),
                now,
            ),
        ).fetchone()
        if task is None or not grant.tasks:
            raise Rejected("task_mismatch")

    def candidates(
        self,
        record_type: str,
        key: str | None,
        after: float | None,
        before: float | None,
        limit: int = 600,
    ) -> list[dict]:
        with self.store.connect() as db:
            rows = db.execute(
                """
                SELECT bridge_records.*, bridge_sources.kind FROM bridge_records
                JOIN bridge_sources ON bridge_records.source=bridge_sources.name
                WHERE type=? AND deleted=0 AND (? IS NULL OR record_key=?)
                  AND (? IS NULL OR observed>=?) AND (? IS NULL OR observed<=?)
                ORDER BY fetched DESC LIMIT ?
            """,
                (record_type, key, key, after, after, before, before, limit),
            )
            return [
                {
                    "source_id": row["source"],
                    "kind": row["kind"],
                    "key": row["record_key"],
                    "observed": row["observed"],
                    "fetched": row["fetched"],
                    "expires": row["expires"],
                    "record": self.vault.open(row["data"], f"{row['source']}:{row['id']}"),
                }
                for row in rows
            ]

    def sources(self) -> list[Grant]:
        with self.store.connect() as db:
            return [
                Grant.from_row(row)
                for row in db.execute("SELECT * FROM bridge_sources ORDER BY name")
            ]

    def source_counts(self, now: float) -> list[dict]:
        counts: dict[tuple[str, str], dict] = {}
        with self.store.connect() as db:
            latest = {
                (row["source"], row["type"]): row["at"]
                for row in db.execute("""
                SELECT source,type,MAX(at) AS at FROM bridge_receipts
                WHERE status='accepted' GROUP BY source,type
            """)
            }
            for row in db.execute(
                "SELECT source,type,expires,fetched FROM bridge_records WHERE deleted=0"
            ):
                key = row["source"], row["type"]
                entry = counts.setdefault(
                    key,
                    {
                        "source": key[0],
                        "type": key[1],
                        "count": 0,
                        "stale": 0,
                        "aging": 0,
                        "last_sync": latest[key],
                    },
                )
                entry["count"] += 1
                if row["expires"] <= now:
                    entry["stale"] += 1
                elif (
                    now
                    >= row["fetched"]
                    + (row["expires"] - row["fetched"]) * self.policy.rule(key[1]).aging_fraction
                ):
                    entry["aging"] += 1
        return [counts[key] for key in sorted(counts)]

    def quarantine(self) -> list[dict]:
        with self.store.connect() as db:
            return [
                dict(row) | {"message": ERRORS.get(row["reason"], "Review this source.")}
                for row in db.execute("SELECT * FROM bridge_quarantine ORDER BY id DESC LIMIT 50")
            ]
