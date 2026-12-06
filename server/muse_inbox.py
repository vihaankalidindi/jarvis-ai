"""Local file intake with bounded, offline document extraction."""

import asyncio
import csv
import io
import json
import os
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from time import time
from uuid import NAMESPACE_URL, uuid4, uuid5

from core.federation.privacy import SensitiveData, check_sensitive
from core.federation.schemas import SPECS

from .muse_store import BridgeError, BridgeStore, digest

FILE_LIMIT = 4_200_000
SUFFIXES = {".json", ".csv", ".md", ".txt", ".pdf", ".png", ".jpeg", ".jpg"}


def extract_pdf(raw: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw), strict=True)
    if reader.is_encrypted:
        raise ValueError("Encrypted PDFs require a text export.")
    parts = []
    length = 0
    for page in reader.pages[:24]:
        text = (page.extract_text() or "")[: 24_000 - length]
        parts.append(text)
        length += len(text)
        if length >= 24_000:
            break
    return "\n".join(parts)[:24_000]


class Inbox:
    def __init__(self, directory: Path, bridge: BridgeStore, *, settle_seconds: float = 2):
        self.directory = directory.expanduser().resolve()
        self.bridge = bridge
        self.settle_seconds = settle_seconds
        self.processed = self.directory / "processed"
        self.rejected = self.directory / "rejected"
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        for folder in (self.processed, self.rejected):
            folder.mkdir(mode=0o700, exist_ok=True)
            if folder.is_symlink():
                raise ValueError("Inbox output folders must be local directories.")

    def scan(self) -> None:
        for path in sorted(self.directory.iterdir())[:64]:
            if path.name.startswith(".") or path.suffix.lower() not in SUFFIXES:
                continue
            try:
                details = path.lstat()
                if (
                    stat.S_ISREG(details.st_mode)
                    and time() - details.st_mtime >= self.settle_seconds
                ):
                    self.process(path, details)
            except (OSError, BridgeError):
                continue

    def process(self, path: Path, details: os.stat_result) -> None:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as file:
            opened = os.fstat(file.fileno())
            if not stat.S_ISREG(opened.st_mode) or identity(opened) != identity(details):
                return
            raw = file.read(FILE_LIMIT + 1)
        if identity(path.lstat()) != identity(details):
            return
        stamp = digest(raw + str(details.st_size).encode())
        rejected = self.rejected / f"{stamp}.json"
        if rejected.exists():
            return
        try:
            check_sensitive(path.name)
            if len(raw) > FILE_LIMIT:
                raise ValueError("File exceeds the inbox limit.")
            envelopes = self.records(path, raw, stamp, details.st_mtime)
            results = self.bridge.ingest(self.bridge.source("inbox"), envelopes)
        except SensitiveData:
            results = [self.bridge.quarantine_file("sensitive_data")]
        except (
            ValueError,
            TypeError,
            UnicodeError,
            RecursionError,
            OSError,
            subprocess.SubprocessError,
        ):
            if self.bridge.source("inbox").paused:
                return
            results = [self.bridge.quarantine_file()]
        if all(result["status"] in ("accepted", "duplicate", "older") for result in results):
            if identity(path.lstat()) == identity(details):
                path.rename(
                    self.processed
                    / f"{stamp[:12]}-{uuid4().hex[:8]}-{path.stem[:120]}{path.suffix}"
                )
        elif any(result["status"] == "quarantined" for result in results):
            try:
                with rejected.open("x", encoding="utf-8") as receipt:
                    json.dump({"status": "quarantined", "results": results}, receipt)
            except FileExistsError:
                pass

    def records(self, path: Path, raw: bytes, stamp: str, observed: float) -> list[object]:
        kind = path.suffix.lower()
        now = self.bridge.clock()
        observed = min(observed, now)
        if kind == ".json":
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and set(parsed) == {"records"}:
                parsed = parsed["records"]
            items = parsed if isinstance(parsed, list) else [parsed]
            if not 1 <= len(items) <= 20:
                raise ValueError("File must contain 1 to 20 envelopes.")
            return [dict(item, source="file") if isinstance(item, dict) else item for item in items]
        if kind == ".csv":
            rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
            records = []
            for index, row in enumerate(rows):
                if index >= 20 or None in row:
                    raise ValueError("CSV imports support 1 to 20 complete rows.")
                record_type = row.pop("type", None)
                key = row.pop("dedupe_key", None)
                if record_type not in SPECS or not key:
                    raise ValueError("CSV rows require a known type and a deduplication key.")
                payload = {
                    name: (
                        value == "true"
                        if name == "completed" and value in ("true", "false")
                        else value
                    )
                    for name, value in row.items()
                    if value not in ("", None)
                }
                records.append(
                    file_envelope(
                        record_type, payload, key, f"{stamp}:{index}", observed, path.name
                    )
                )
            if not records:
                raise ValueError("CSV file has no records.")
            return records
        if kind == ".pdf":
            text = subprocess.run(
                [sys.executable, "-m", "server.muse_inbox"],
                input=raw,
                capture_output=True,
                timeout=15,
                check=True,
            ).stdout.decode("utf-8")
            format_name = "pdf"
        elif kind in (".png", ".jpeg", ".jpg"):
            text = subprocess.run(
                ["tesseract", "stdin", "stdout"],
                input=raw,
                capture_output=True,
                timeout=15,
                check=True,
                env={**os.environ, "OMP_THREAD_LIMIT": "2"},
            ).stdout.decode("utf-8")
            format_name = "image"
        else:
            text = raw.decode("utf-8-sig")
            format_name = "markdown" if kind == ".md" else "text"
        check_sensitive(text)
        key = "file:" + digest(path.name.encode())
        return [
            file_envelope(
                "document",
                {"title": path.stem[:240], "text": text.strip()[:24_000], "format": format_name},
                key,
                stamp,
                observed,
                path.name,
            )
        ]


def file_envelope(
    kind: str, payload: dict, key: str, stamp: str, observed: float, title: str
) -> dict:
    timestamp = datetime.fromtimestamp(observed, timezone.utc).isoformat()
    return {
        "id": str(uuid5(NAMESPACE_URL, "jarvis-inbox:" + stamp)),
        "source": "file",
        "type": kind,
        "domain": SPECS[kind].domain,
        "payload": payload,
        "observed_at": timestamp,
        "fetched_at": timestamp,
        "confidence": 1.0,
        "provenance": {"app": ("Inbox " + title)[:240]},
        "dedupe_key": key,
    }


def identity(entry: os.stat_result) -> tuple[int, int, int, int]:
    return entry.st_dev, entry.st_ino, entry.st_size, entry.st_mtime_ns


async def watch(inbox: Inbox) -> None:
    while True:
        await asyncio.to_thread(inbox.scan)
        await asyncio.sleep(4)


if __name__ == "__main__":
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
    print(extract_pdf(sys.stdin.buffer.read(FILE_LIMIT)))
