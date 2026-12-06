import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from time import time
from uuid import uuid4

from core import audit
from core.permissions import Permission


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = path
        try:
            path.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            pass
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode = WAL;
                CREATE TABLE IF NOT EXISTS approvals (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, tool TEXT NOT NULL, args TEXT NOT NULL,
                    summary TEXT NOT NULL, expires REAL NOT NULL, status TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY, at REAL NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS alarms (
                    id INTEGER PRIMARY KEY, due REAL NOT NULL, title TEXT NOT NULL, kind TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY, at REAL NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL
                );
            """)
            audit.initialize(db)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def record(
        self, owner: str, tool: str, status: str, detail: str, permission: Permission | None = None,
    ) -> None:
        with self.connect() as db:
            audit.append(db, owner, tool, status, detail, permission)

    def propose(self, owner: str, tool: str, args: dict, summary: str, *, audit_detail: str | None = None) -> str:
        approval = uuid4().hex
        with self.connect() as db:
            db.execute("INSERT INTO approvals VALUES (?,?,?,?,?,?,?)", (
                approval, owner, tool, json.dumps(args), summary, time() + 300, "pending",
            ))
            audit.append(db, owner, tool, "pending", f"{approval} {audit_detail or 'Awaiting review'}",
                         Permission.ACT)
        return approval

    def claim(self, approval: str, owner: str, approved: bool) -> sqlite3.Row | None:
        with self.connect() as db:
            entry = db.execute("""
                UPDATE approvals SET status=? WHERE id=? AND owner=? AND expires>? AND status='pending'
                RETURNING tool,args,summary
            """, ("running" if approved else "denied", approval, owner, time())).fetchone()
            if entry is not None and approved:
                audit.append(db, owner, entry["tool"], "approved", f"{approval} Accepted by owner", Permission.ACT)
            return entry

    def finish(self, approval: str, owner: str, tool: str, status: str, detail: str, *, answer: str | None = None) -> None:
        with self.connect() as db:
            db.execute("UPDATE approvals SET status=?,args='{}',summary='' WHERE id=? AND owner=?", (status, approval, owner))
            audit.append(db, owner, tool, status, f"{approval} {detail}", Permission.ACT)
            if answer:
                db.execute("INSERT INTO messages (at,role,content) VALUES (?,?,?)", (time(), "assistant", answer))

    def audit(self, limit: int = 100, before: int | None = None) -> list[dict]:
        with self.connect() as db:
            return audit.recent(db, limit, before)

    def alarms(self) -> list[dict]:
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM alarms WHERE due>=? ORDER BY due LIMIT 200", (time() - 86400,),
            )]

    def history(self, limit: int = 100) -> list[dict]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in reversed(rows)]

    def save_turn(self, prompt: str, answer: str) -> None:
        with self.connect() as db:
            db.executemany("INSERT INTO messages (at,role,content) VALUES (?,?,?)", (
                (time(), "user", prompt), (time(), "assistant", answer),
            ))
