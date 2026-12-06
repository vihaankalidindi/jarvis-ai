import shutil
import subprocess
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.backup import DATABASE, SETTINGS, create, restore
from server.memory import DIMENSIONS, Memory, MemoryDraft
from server.dashboard_auth import enroll, read_secret
from server.muse_keys import bridge_key
from server.storage import Store


@unittest.skipUnless(
    shutil.which("age") and shutil.which("age-keygen"), "Install age for encrypted restore tests"
)
class BackupTests(unittest.TestCase):
    def test_two_ciphertext_copies_restore_database_and_config(self):
        with TemporaryDirectory() as folder:
            workspace = Path(folder)
            source = workspace / "source"
            state = Store(source / DATABASE)
            state.save_turn("fixture prompt", "fixture answer")
            approval = state.propose("local", "fixture", {}, "Fixture confirmation")
            if find_spec("sqlite_vec"):
                Memory(state).add(
                    MemoryDraft(kind="fact", text="fixture memory"), [0.1] * DIMENSIONS
                )
            settings = '{"JARVIS_MEMORY":"1"}\n'
            (source / SETTINGS).write_text(settings, encoding="utf-8")
            identity = workspace / "identity.txt"
            subprocess.run(
                ["age-keygen", "-o", str(identity)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
            )
            recipient = subprocess.check_output(
                ["age-keygen", "-y", str(identity)], text=True
            ).strip()
            destinations = [workspace / "first", workspace / "second"]
            for destination in destinations:
                destination.mkdir()
            backups = create("age", source, recipient, destinations)
            self.assertEqual(len(backups), 2)
            first, second = (path.read_bytes() for path in backups)
            self.assertEqual(first, second)
            self.assertTrue(first.startswith(b"age-encryption.org/v1"))
            self.assertNotIn(b"fixture prompt", first)
            restored = workspace / "restored"
            restore("age", backups[1], identity, restored)
            rebuilt = Store(restored / DATABASE)
            self.assertEqual(rebuilt.history()[0]["content"], "fixture prompt")
            self.assertIsNone(rebuilt.claim(approval, "local", True))
            self.assertEqual((restored / SETTINGS).read_text(encoding="utf-8"), settings)
            if find_spec("sqlite_vec"):
                self.assertEqual(Memory(rebuilt).records()[0]["text"], "fixture memory")
            with self.assertRaisesRegex(ValueError, "new restore directory"):
                restore("age", backups[1], identity, restored)

    def test_restore_private_toml_and_development_keys(self):
        with (
            TemporaryDirectory() as folder,
            patch.dict("os.environ", {"JARVIS_DASHBOARD_DEV": "1", "JARVIS_MUSE_DEV": "1"}),
        ):
            root = Path(folder)
            source = root / "source"
            Store(source / DATABASE).save_turn("question", "reply")
            enroll(source)
            original_dashboard = read_secret(source)
            original_bridge = bridge_key(source, create=True)
            config = root / "jarvis.local.toml"
            config.write_text('fast_model = "qwen3:8b"\n', encoding="utf-8")
            (source / "muse-policy.json").write_text("{}\n", encoding="utf-8")
            identity = root / "identity.txt"
            subprocess.run(["age-keygen", "-o", str(identity)], capture_output=True, check=True)
            recipient = subprocess.check_output(
                ["age-keygen", "-y", str(identity)], text=True
            ).strip()
            target = root / "backups"
            target.mkdir()
            archive = create("age", source, recipient, [target], config=config)[0]
            self.assertNotIn(original_bridge, archive.read_bytes())
            restored = root / "restored"
            restore("age", archive, identity, restored)
            self.assertEqual((restored / "jarvis.local.toml").read_text(), config.read_text())
            self.assertEqual((restored / "muse-policy.json").read_text(), "{}\n")
            self.assertEqual(bridge_key(restored), original_bridge)
            self.assertEqual(read_secret(restored), original_dashboard)
            self.assertEqual((restored / "muse.key").stat().st_mode & 0o777, 0o600)
