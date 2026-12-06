import math
import struct
from collections.abc import Iterator
from contextlib import contextmanager
from sqlite3 import Connection
from time import time

import httpx

from core import audit
from core.memory import MemoryDraft as MemoryDraft
from core.memory import MemorySearch as MemorySearch
from core.permissions import Permission

from .storage import Store
from .tools import Args, Tool, ToolError

EMBEDDING_MODEL = "nomic-embed-text"
DIMENSIONS = 768


class MemoryChange(Args):
    replacement: MemoryDraft | None = None


class RecordedChange(MemoryChange):
    id: int
    revision: int
    vector: list[float] | None = None


async def embed(client: httpx.AsyncClient, text: str) -> list[float]:
    try:
        response = await client.post("/api/embed", json={"model": EMBEDDING_MODEL, "input": text})
        response.raise_for_status()
        vector = response.json()["embeddings"][0]
        if len(vector) == DIMENSIONS and all(
            isinstance(value, (float, int)) and math.isfinite(value) and abs(value) <= 3.4e38
            for value in vector
        ):
            return vector
    except (httpx.HTTPError, IndexError, KeyError, TypeError, ValueError, OverflowError):
        pass
    raise ToolError(f"Local embeddings are unavailable. Run `ollama pull {EMBEDDING_MODEL}`.")


class Memory:
    def __init__(self, store: Store):
        self.store = store
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, updated REAL NOT NULL, kind TEXT NOT NULL,
                    text TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1, project TEXT
                )
            """)
            if "project" not in {row[1] for row in db.execute("PRAGMA table_info(memories)")}:
                db.execute("ALTER TABLE memories ADD COLUMN project TEXT")
            db.execute("CREATE INDEX IF NOT EXISTS memories_project ON memories (project, id)")
            db.execute(
                f"CREATE VIRTUAL TABLE IF NOT EXISTS memory_vectors USING vec0(embedding FLOAT[{DIMENSIONS}])"
            )

    @contextmanager
    def connect(self) -> Iterator[Connection]:
        import sqlite_vec

        with self.store.connect() as db:
            db.enable_load_extension(True)
            try:
                sqlite_vec.load(db)
            finally:
                db.enable_load_extension(False)
            yield db

    def records(self, project: str | None = None, before: int | None = None) -> list[dict]:
        with self.connect() as db:
            return [dict(row) for row in db.execute("""
                SELECT * FROM memories
                WHERE (? IS NULL OR project = ?) AND (? IS NULL OR id < ?)
                ORDER BY id DESC LIMIT 500
            """, (project, project, before, before))]

    def nonempty(self, project: str | None = None) -> bool:
        with self.connect() as db:
            return db.execute(
                "SELECT 1 FROM memories WHERE ? IS NULL OR project = ? LIMIT 1", (project, project)
            ).fetchone() is not None

    def add(self, draft: MemoryDraft, vector: list[float], *, owner: str = "local") -> int:
        with self.connect() as db:
            record = db.execute(
                "INSERT INTO memories (updated,kind,text,project) VALUES (?,?,?,?) RETURNING id",
                (time(), draft.kind, draft.text, draft.project),
            ).fetchone()["id"]
            db.execute("INSERT INTO memory_vectors (rowid,embedding) VALUES (?,?)",
                       (record, struct.pack(f"<{DIMENSIONS}f", *vector)))
            audit.append(db, owner, "memory_add", "completed", f"Saved record {record}", Permission.DRAFT)
            return record

    def search(self, vector: list[float], limit: int = 5, project: str | None = None) -> list[dict]:
        project_filter = ""
        params = (struct.pack(f"<{DIMENSIONS}f", *vector), limit)
        if project is not None:
            project_filter = "AND rowid IN (SELECT id FROM memories WHERE project = ?)"
            params += (project,)
        with self.connect() as db:
            return [dict(row) for row in db.execute(f"""
                SELECT memories.*, nearest.distance FROM (
                    SELECT rowid, distance FROM memory_vectors
                    WHERE embedding MATCH ? AND k=? {project_filter} ORDER BY distance
                ) AS nearest JOIN memories ON memories.id=nearest.rowid ORDER BY nearest.distance
            """, params)]

    def propose(self, owner: str, id: int, change: MemoryChange, vector: list[float] | None) -> dict:
        with self.connect() as db:
            old = db.execute("SELECT * FROM memories WHERE id=?", (id,)).fetchone()
        if old is None:
            raise ToolError("That memory does not exist.")
        previous = f"{old['kind']} (project {old['project']!r}) {old['text']!r}"
        draft = change.replacement
        if draft is None:
            summary = f"Delete memory {id}, {previous}"
        else:
            summary = (
                f"Replace memory {id}, {previous}, with "
                f"{draft.kind} (project {draft.project!r}) {draft.text!r}"
            )
        recorded = RecordedChange(id=id, revision=old["revision"], replacement=change.replacement, vector=vector)
        token = self.store.propose(owner, "memory_change", recorded.model_dump(mode="json"), summary,
                                   audit_detail=f"Reviewed change to memory {id}")
        return {"id": token, "summary": summary}

    def change(self, recorded: RecordedChange) -> str:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            args = (recorded.id, recorded.revision)
            if db.execute("SELECT 1 FROM memories WHERE id=? AND revision=?", args).fetchone() is None:
                raise ToolError("The memory changed. Review it again before approving.")
            db.execute("DELETE FROM memory_vectors WHERE rowid=?", (recorded.id,))
            if recorded.replacement is None:
                db.execute("DELETE FROM memories WHERE id=?", (recorded.id,))
                return "Memory deleted."
            draft = recorded.replacement
            if recorded.vector is None:
                raise ToolError("The reviewed memory change is missing its local embedding.")
            db.execute("UPDATE memories SET updated=?,kind=?,text=?,project=?,revision=revision+1 WHERE id=?",
                       (time(), draft.kind, draft.text, draft.project, recorded.id))
            db.execute("INSERT INTO memory_vectors (rowid,embedding) VALUES (?,?)",
                       (recorded.id, struct.pack(f"<{DIMENSIONS}f", *recorded.vector)))
        return "Memory updated."

    def approval_tool(self) -> Tool:
        return Tool("Apply a reviewed memory change.", RecordedChange, self.change, Permission.ACT,
                    confirm=lambda _: "Change memory", visible=False)
