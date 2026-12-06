"""Approval and delivery for explicit, single-use Muse tasks."""

from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import Field, StrictBool

from core import audit
from core.federation.privacy import check_sensitive
from core.federation.schemas import Contract, Identifier, Summary
from core.permissions import Permission

from .muse_store import BridgeError, BridgeStore, Grant, digest


class TaskDraft(Contract):
    source: Identifier
    kind: Literal["fetch", "export", "screenshot"]
    expected_type: Identifier
    instructions: Summary
    deadline_minutes: Annotated[int, Field(strict=True, ge=5, le=1440)] = 30


class Decide(Contract):
    approved: StrictBool


class Claim(Contract):
    claim_id: UUID


class Failed(Claim):
    reason: Literal["unavailable", "permission_required", "schema_mismatch", "cancelled"]


class Outbox:
    def __init__(self, bridge: BridgeStore):
        self.bridge = bridge

    def draft(self, owner: str, value: TaskDraft) -> str:
        check_sensitive(value.model_dump(mode="json"))
        task_id = str(uuid4())
        now = self.bridge.clock()
        with self.bridge.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            source = self.bridge.load_source(db, value.source)
            if (
                not source.tasks
                or source.token is None
                or source.paused
                or value.expected_type not in source.writes
            ):
                raise BridgeError(
                    422, "Choose an active source with tasks and the requested write scope."
                )
            db.execute(
                """
                INSERT INTO bridge_tasks VALUES (?,?,?,?,?,?,?,'pending',NULL,NULL,?)
            """,
                (
                    task_id,
                    value.source,
                    owner,
                    value.kind,
                    value.expected_type,
                    self.bridge.vault.seal(value.instructions, f"task:{task_id}"),
                    now + value.deadline_minutes * 60,
                    now,
                ),
            )
            audit.append(db, owner, "muse_task", "pending", task_id, Permission.ACT)
        return task_id

    def decide(self, owner: str, task_id: UUID, approved: bool) -> str:
        status = "queued" if approved else "declined"
        with self.bridge.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            task = db.execute(
                """
                SELECT * FROM bridge_tasks WHERE id=? AND owner=? AND status='pending' AND deadline>?
            """,
                (str(task_id), owner, self.bridge.clock()),
            ).fetchone()
            if task is None:
                raise BridgeError(
                    409, "This approval expired, was decided, or belongs to another device."
                )
            if approved:
                source = self.bridge.load_source(db, task["source"])
                if source.paused or source.token is None:
                    raise BridgeError(423, "Review the source before approving this task.")
            db.execute("UPDATE bridge_tasks SET status=? WHERE id=?", (status, str(task_id)))
            audit.append(
                db,
                owner,
                "muse_task",
                "approved" if approved else "declined",
                str(task_id),
                Permission.ACT,
            )
        return status

    def queued(self, grant: Grant) -> list[dict]:
        with self.bridge.store.connect() as db:
            grant = self.bridge.active(db, grant)
            self.require_tasks(grant)
            return [
                dict(row) | {"permission": "ACT"}
                for row in db.execute(
                    """
                SELECT id,kind,expected AS expected_type,deadline FROM bridge_tasks
                WHERE source=? AND status='queued' AND deadline>? ORDER BY created LIMIT 25
            """,
                    (grant.name, self.bridge.clock()),
                )
            ]

    def claim(self, grant: Grant, task_id: UUID, claim: Claim) -> dict:
        with self.bridge.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            grant = self.bridge.active(db, grant)
            self.require_tasks(grant)
            claim_hash = digest(str(claim.claim_id).encode())
            task = db.execute(
                """
                SELECT * FROM bridge_tasks WHERE id=? AND source=? AND deadline>?
                  AND (status='queued' OR (status='claimed' AND claim=?))
            """,
                (str(task_id), grant.name, self.bridge.clock(), claim_hash),
            ).fetchone()
            if task is None:
                raise BridgeError(409, "This task is unavailable or already claimed.")
            if task["status"] == "queued":
                db.execute(
                    "UPDATE bridge_tasks SET status='claimed', claim=? WHERE id=?",
                    (claim_hash, str(task_id)),
                )
                audit.append(db, grant.name, "muse_task", "claimed", str(task_id), Permission.ACT)
            return {
                "id": task["id"],
                "kind": task["kind"],
                "expected_type": task["expected"],
                "permission": "ACT",
                "deadline": task["deadline"],
                "claim_id": str(claim.claim_id),
                "instructions": self.bridge.vault.open(task["instructions"], f"task:{task_id}"),
            }

    def fail(self, grant: Grant, task_id: UUID, report: Failed) -> None:
        with self.bridge.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            grant = self.bridge.active(db, grant)
            self.require_tasks(grant)
            found = db.execute(
                """
                UPDATE bridge_tasks SET status='failed', result=?
                WHERE id=? AND source=? AND status='claimed' AND claim=? AND deadline>? RETURNING id
            """,
                (
                    report.reason,
                    str(task_id),
                    grant.name,
                    digest(str(report.claim_id).encode()),
                    self.bridge.clock(),
                ),
            ).fetchone()
            if found is None:
                raise BridgeError(409, "This claim is no longer available.")
            audit.append(
                db, grant.name, "muse_task", "failed", f"{task_id} {report.reason}", Permission.ACT
            )

    def dashboard(self, owner: str) -> list[dict]:
        now = self.bridge.clock()
        with self.bridge.store.connect() as db:
            rows = db.execute(
                "SELECT * FROM bridge_tasks WHERE owner=? ORDER BY created DESC LIMIT 40", (owner,)
            )
            return [
                {
                    "id": row["id"],
                    "source": row["source"],
                    "kind": row["kind"],
                    "expected_type": row["expected"],
                    "deadline": row["deadline"],
                    "permission": "ACT",
                    "status": "expired"
                    if row["deadline"] <= now and row["status"] in ("pending", "queued", "claimed")
                    else row["status"],
                    "instructions": self.bridge.vault.open(
                        row["instructions"], f"task:{row['id']}"
                    ),
                    "result": row["result"],
                }
                for row in rows
            ]

    @staticmethod
    def require_tasks(grant: Grant) -> None:
        if not grant.tasks:
            raise BridgeError(403, "This source has no task scope.")
