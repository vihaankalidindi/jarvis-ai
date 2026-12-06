import sqlite3

import pytest

from core.permissions import Permission
from server.storage import Store


def test_audit_preserves_existing_entries_and_is_append_only(tmp_path):
    path = tmp_path / "existing.sqlite3"
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE audit (
                id INTEGER PRIMARY KEY, at REAL NOT NULL, owner TEXT NOT NULL,
                tool TEXT NOT NULL, status TEXT NOT NULL, detail TEXT NOT NULL
            );
            INSERT INTO audit VALUES (1, 0, 'local', 'notes_list', 'completed', 'Old entry');
        """)
    store = Store(path)
    store.record("local", "notes_list", "completed", "Returned a result", Permission.READ)
    current = store.audit(limit=1)[0]
    assert current["permission"] == "READ"
    previous = store.audit(before=current["id"])[0]
    assert previous["detail"] == "Old entry"
    assert previous["permission"] is None
    with pytest.raises(sqlite3.IntegrityError, match="append-only"), store.connect() as db:
        db.execute("UPDATE audit SET detail = '' WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"), store.connect() as db:
        db.execute("DELETE FROM audit WHERE id = 1")
