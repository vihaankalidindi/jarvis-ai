import gzip
import struct
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.build_macos_pkg import check_payload


class MacPackageTests(unittest.TestCase):
    def check_content(self, encoding: str, data: bytes) -> None:
        toc = (
            '<xar><toc><file><name>Component.pkg</name><type>directory</type>'
            '<file><name>Payload</name><data><offset>4</offset>'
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
