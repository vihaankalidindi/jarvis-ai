import math
import struct
from collections.abc import Iterator
from contextlib import contextmanager
from sqlite3 import Connection
from time import time
from typing import Annotated, Literal

import httpx
from pydantic import StringConstraints

from .storage import Store
from .tools import Args, Tool, ToolError

EMBEDDING_MODEL = "nomic-embed-text"
DIMENSIONS = 768
MemoryText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class MemoryDraft(Args):
    kind: Literal["fact", "preference", "summary"]
    text: MemoryText


class MemorySearch(Args):
    query: MemoryText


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
        if len(vector) == DIMENSIONS and all(isinstance(value, (float, int)) and math.isfinite(value) for value in vector):
            return vector
    except (httpx.HTTPError, IndexError, KeyError, TypeError, ValueError):
        pass
    raise ToolError(f"Local embeddings are unavailable. Run `ollama pull {EMBEDDING_MODEL}`.")


class Memory:
    def __init__(self, store: Store):
        self.store = store
        with self.connect() as db:
            db.executescript(f"""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, updated REAL NOT NULL, kind TEXT NOT NULL,
                    text TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS memory_vectors USING vec0(embedding FLOAT[{DIMENSIONS}]);
            """)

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

    def records(self) -> list[dict]:
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM memories ORDER BY id DESC LIMIT 500")]

    def nonempty(self) -> bool:
        with self.connect() as db:
            return db.execute("SELECT 1 FROM memories LIMIT 1").fetchone() is not None

    def add(self, draft: MemoryDraft, vector: list[float]) -> int:
        with self.connect() as db:
            row = db.execute("INSERT INTO memories (updated,kind,text) VALUES (?,?,?) RETURNING id",
                             (time(), draft.kind, draft.text)).fetchone()
            db.execute("INSERT INTO memory_vectors (rowid,embedding) VALUES (?,?)", (row["id"], struct.pack(f"<{DIMENSIONS}f", *vector)))
            return row["id"]

    def search(self, vector: list[float], limit: int = 5) -> list[dict]:
        with self.connect() as db:
            return [dict(row) for row in db.execute("""
                SELECT memories.*, nearest.distance FROM (
                    SELECT rowid, distance FROM memory_vectors WHERE embedding MATCH ? AND k=? ORDER BY distance
                ) AS nearest JOIN memories ON memories.id=nearest.rowid ORDER BY nearest.distance
            """, (struct.pack(f"<{DIMENSIONS}f", *vector), limit))]

    def propose(self, owner: str, id: int, change: MemoryChange, vector: list[float] | None) -> dict:
        with self.connect() as db:
            old = db.execute("SELECT * FROM memories WHERE id=?", (id,)).fetchone()
        if old is None:
            raise ToolError("That memory does not exist.")
        summary = f"Delete memory {id}, {old['text']!r}" if change.replacement is None else (
            f"Replace memory {id}, {old['text']!r}, with {change.replacement.text!r}"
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
            db.execute("UPDATE memories SET updated=?,kind=?,text=?,revision=revision+1 WHERE id=?",
                       (time(), draft.kind, draft.text, recorded.id))
            db.execute("INSERT INTO memory_vectors (rowid,embedding) VALUES (?,?)",
                       (recorded.id, struct.pack(f"<{DIMENSIONS}f", *recorded.vector)))
        return "Memory updated."

    def approval_tool(self) -> Tool:
        return Tool("Apply a reviewed memory change.", RecordedChange, self.change,
                    confirm=lambda _: "Change memory", visible=False)
