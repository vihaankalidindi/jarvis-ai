import json
import shutil

import pytest

from scripts.backup import restore
from scripts.scheduled_backup import active_data, run
from server.backup_control import destinations, recipient, write_private
from server.storage import Store


def test_installed_backup_can_encrypt_and_restore_without_a_terminal(monkeypatch, tmp_path):
    age = shutil.which("age")
    keygen = shutil.which("age-keygen")
    if age is None or keygen is None:
        pytest.skip("The free age tools are not installed in this test environment.")
    support = tmp_path / "Jarvis"
    data = support / "data"
    store = Store(data / "jarvis.sqlite3")
    store.record("local", "fixture", "completed", "A private test note")
    disk = tmp_path / "Backup Drive"
    disk.mkdir()
    monkeypatch.setenv("JARVIS_AGE_KEYGEN_BIN", keygen)
    public = recipient(support)
    assert public.startswith("age1")
    assert (support / "backup" / "identity.txt").stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError, match="outside Jarvis data"):
        destinations(support, [str(data)])
    write_private(
        support / "backup" / "settings.json",
        json.dumps(
            {
                "destinations": [str(disk)],
                "scheduled": True,
                "hour": 2,
                "recipient": public,
            }
        ),
    )
    source = tmp_path / "bundle"
    (source / "bin").mkdir(parents=True)
    (source / "bin" / "age").symlink_to(age)
    copies = run(support, source)
    assert len(copies) == 1 and copies[0].is_file()
    restored = support / "restores" / "test-copy"
    restore(age, copies[0], support / "backup" / "identity.txt", restored)
    assert (restored / "jarvis.sqlite3").is_file()
    write_private(support / "active-data", str(restored) + "\n")
    assert active_data(support) == restored
