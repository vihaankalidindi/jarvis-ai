"""Append-only metadata for local tool requests and outcomes."""

from sqlite3 import Connection
from time import time
from typing import Any

from .permissions import Permission


def initialize(db: Connection) -> None:
    db.execute("BEGIN IMMEDIATE")
    db.execute("""
        CREATE TABLE IF NOT EXISTS audit (
            id INTEGER PRIMARY KEY, at REAL NOT NULL, owner TEXT NOT NULL,
            tool TEXT NOT NULL, status TEXT NOT NULL, detail TEXT NOT NULL, permission TEXT
        )
    """)
    if "permission" not in {row[1] for row in db.execute("PRAGMA table_info(audit)")}:
        db.execute("ALTER TABLE audit ADD COLUMN permission TEXT")
    db.execute("""
        CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
        BEGIN SELECT RAISE(ABORT, 'Audit entries are append-only'); END
    """)
    db.execute("""
        CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
        BEGIN SELECT RAISE(ABORT, 'Audit entries are append-only'); END
    """)


def append(
    db: Connection,
    owner: str,
    tool: str,
    status: str,
    detail: str,
    permission: Permission | None = None,
) -> None:
    db.execute(
        "INSERT INTO audit (at,owner,tool,status,detail,permission) VALUES (?,?,?,?,?,?)",
        (time(), owner, tool, status, detail, permission),
    )


def recent(db: Connection, limit: int, before: int | None) -> list[dict[str, Any]]:
    if before is None:
        rows = db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))
    else:
        rows = db.execute(
            "SELECT * FROM audit WHERE id < ? ORDER BY id DESC LIMIT ?", (before, limit)
        )
    return [dict(row) for row in rows]
