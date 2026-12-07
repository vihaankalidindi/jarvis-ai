import gzip
import struct
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.build_macos_pkg import check_payload, stage_app


class MacPackageTests(unittest.TestCase):
    def check_content(self, encoding: str, data: bytes) -> None:
        toc = (
            "<xar><toc><file><name>Component.pkg</name><type>directory</type>"
            "<file><name>Payload</name><data><offset>4</offset>"
            f'<encoding style="{encoding}"/></data></file></file></toc></xar>'
        ).encode()
        compressed = zlib.compress(toc)
        header = struct.pack(">4sHHQQI", b"xar!", 28, 1, len(compressed), len(toc), 0)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "fixture.pkg"
            path.write_bytes(header + compressed + b"\0" * 4 + data)
            check_payload(path)

    def test_accepts_gzip_at_the_recorded_xar_offset(self):
        self.check_content("application/octet-stream", gzip.compress(b"cpio fixture"))

    def test_rejects_a_second_layer_of_xar_compression(self):
        wrapped = zlib.compress(gzip.compress(b"cpio fixture"))
        with self.assertRaisesRegex(ValueError, "stored directly"):
            self.check_content("application/x-gzip", wrapped)

    def test_rejects_gzip_advertised_but_not_present_at_the_offset(self):
        with self.assertRaisesRegex(ValueError, "cannot read a gzip payload"):
            self.check_content("application/octet-stream", b"not gzip")

    def test_installer_stages_the_product_app_with_dashboard_and_prebuilt_helper(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "README.md").write_text("Jarvis")
            icon = root / "web/public/icons/jarvis-ai-1254.png"
            icon.parent.mkdir(parents=True)
            icon.write_bytes(b"icon fixture")
            dashboard = root / "web/dist"
            dashboard.mkdir()
            (dashboard / "index.html").write_text("Jarvis dashboard")
            app_binary = root / "app-binary"
            bridge_binary = root / "bridge-binary"
            icon_binary = root / "icon-binary"
            age_binary = root / "age-binary"
            keygen_binary = root / "age-keygen-binary"
            app_binary.write_bytes(b"native app fixture")
            bridge_binary.write_bytes(b"automation fixture")
            icon_binary.write_bytes(b"icns fixture")
            age_binary.write_bytes(b"age fixture")
            keygen_binary.write_bytes(b"keygen fixture")
            payload = root / "payload"
            with patch("scripts.build_macos_pkg.ROOT", root):
                identifier, version = stage_app(
                    payload,
                    app_binary=app_binary,
                    automation_binary=bridge_binary,
                    icon_binary=icon_binary,
                    age_binary=age_binary,
                    age_keygen_binary=keygen_binary,
                )
            app = payload / "Jarvis.app/Contents"
            self.assertEqual((identifier, version), ("local.jarvis.app", "0.3.0"))
            self.assertEqual((app / "MacOS/Jarvis").read_bytes(), b"native app fixture")
            self.assertEqual(
                (app / "Resources/jarvis/bin/jarvis-automation").read_bytes(), b"automation fixture"
            )
            self.assertTrue((app / "Resources/jarvis/web/dist/index.html").is_file())
            self.assertEqual((app / "Resources/Jarvis.icns").read_bytes(), b"icns fixture")
            self.assertTrue((app / "Resources/jarvis/bin/age").stat().st_mode & 0o111)
            self.assertTrue((app / "Resources/bootstrap.sh").stat().st_mode & 0o111)
            self.assertFalse((payload / "Jarvis Setup.app").exists())
