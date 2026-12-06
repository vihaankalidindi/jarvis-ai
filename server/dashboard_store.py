"""Dashboard state backed by the existing local SQLite database."""

import hashlib
import re
import secrets
from time import time

from core import audit
from core.permissions import Permission

from .dashboard_auth import STEP
from .storage import Store

SESSION_SECONDS = 7 * 86400
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class CaptureConflict(ValueError):
    pass


class DashboardStore:
    def __init__(self, store: Store):
        self.store = store
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS dashboard_sessions (
                    token TEXT PRIMARY KEY, owner TEXT NOT NULL, expires REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS dashboard_codes (step INTEGER PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS capture_tokens (token TEXT PRIMARY KEY, owner TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS dashboard_captures (
                    note_id INTEGER PRIMARY KEY, owner TEXT NOT NULL, request_id TEXT NOT NULL,
                    UNIQUE(owner, request_id)
                );
                CREATE TABLE IF NOT EXISTS ntfy_deliveries (alarm_id INTEGER PRIMARY KEY);
            """)

    def start_session(self, owner: str, step: int, now: float) -> str | None:
        token = secrets.token_urlsafe(32)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM dashboard_codes WHERE step < ?", (int(now) // STEP - 1,))
            used = db.execute("INSERT OR IGNORE INTO dashboard_codes VALUES (?)", (step,))
            if used.rowcount == 0:
                return None
            db.execute("DELETE FROM dashboard_sessions WHERE expires <= ?", (now,))
            db.execute(
                "INSERT INTO dashboard_sessions VALUES (?,?,?)",
                (token_digest(token), owner, now + SESSION_SECONDS),
            )
            audit.append(db, owner, "dashboard_login", "completed", "Device signed in")
        return token

    def signed_in(self, token: str, owner: str) -> bool:
        if not TOKEN.fullmatch(token):
            return False
        with self.store.connect() as db:
            return (
                db.execute(
                    "SELECT 1 FROM dashboard_sessions WHERE token=? AND owner=? AND expires>?",
                    (token_digest(token), owner, time()),
                ).fetchone()
                is not None
            )

    def sign_out(self, token: str, owner: str) -> None:
        if TOKEN.fullmatch(token):
            with self.store.connect() as db:
                db.execute(
                    "DELETE FROM dashboard_sessions WHERE token=? AND owner=?",
                    (token_digest(token), owner),
                )

    def revoke_sessions(self, owner: str) -> int:
        with self.store.connect() as db:
            return db.execute("DELETE FROM dashboard_sessions WHERE owner=?", (owner,)).rowcount

    def issue_capture_token(self, owner: str) -> str:
        token = secrets.token_urlsafe(32)
        with self.store.connect() as db:
            db.execute("INSERT INTO capture_tokens VALUES (?,?)", (token_digest(token), owner))
        return token

    def revoke_capture_tokens(self, owner: str) -> int:
        with self.store.connect() as db:
            return db.execute("DELETE FROM capture_tokens WHERE owner=?", (owner,)).rowcount

    def can_capture(self, token: str, owner: str) -> bool:
        if not TOKEN.fullmatch(token):
            return False
        with self.store.connect() as db:
            return (
                db.execute(
                    "SELECT 1 FROM capture_tokens WHERE token=? AND owner=?",
                    (token_digest(token), owner),
                ).fetchone()
                is not None
            )

    def capture(self, owner: str, text: str, request_id: str) -> int:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                """
                SELECT notes.id, notes.body FROM dashboard_captures
                JOIN notes ON notes.id=dashboard_captures.note_id WHERE owner=? AND request_id=?
            """,
                (owner, request_id),
            ).fetchone()
            if existing is not None:
                if text != existing["body"]:
                    raise CaptureConflict("This request ID already belongs to a different note.")
                return existing["id"]
            note = db.execute(
                "INSERT INTO notes (at,title,body) VALUES (?,?,?) RETURNING id",
                (time(), "Quick capture", text),
            ).fetchone()
            db.execute(
                "INSERT INTO dashboard_captures VALUES (?,?,?)", (note["id"], owner, request_id)
            )
            audit.append(
                db,
                owner,
                "quick_capture",
                "completed",
                f"Saved note {note['id']}",
                Permission.DRAFT,
            )
            return note["id"]

    def recent_captures(self) -> list[dict]:
        with self.store.connect() as db:
            return [
                dict(row)
                for row in db.execute("""
                SELECT notes.id, notes.at, notes.body FROM dashboard_captures
                JOIN notes ON notes.id=dashboard_captures.note_id ORDER BY notes.id DESC LIMIT 12
            """)
            ]

    def reminders(self) -> list[dict]:
        now = time()
        with self.store.connect() as db:
            return [
                dict(row)
                for row in db.execute(
                    """
                SELECT id,due,title,kind,due<=? AS ready FROM alarms
                WHERE due>=? ORDER BY due LIMIT 40
            """,
                    (now, now - 3600),
                )
            ]

    def pending_approvals(self, owner: str) -> list[dict]:
        with self.store.connect() as db:
            return [
                dict(row)
                for row in db.execute(
                    """
                SELECT id,summary,expires FROM approvals
                WHERE owner=? AND expires>? AND status='pending' ORDER BY expires
            """,
                    (owner, time()),
                )
            ]

    def pending_ntfy(self, now: float) -> list[dict]:
        with self.store.connect() as db:
            return [
                dict(row)
                for row in db.execute(
                    """
                    SELECT id,kind FROM alarms WHERE due BETWEEN ? AND ?
                AND id NOT IN (SELECT alarm_id FROM ntfy_deliveries) ORDER BY due LIMIT 10
            """,
                    (now - 3600, now),
                )
            ]

    def delivered_ntfy(self, alarm_id: int) -> None:
        with self.store.connect() as db:
            db.execute("INSERT OR IGNORE INTO ntfy_deliveries VALUES (?)", (alarm_id,))
