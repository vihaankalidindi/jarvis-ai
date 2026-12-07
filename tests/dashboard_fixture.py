"""Disposable local backend for browser smoke tests."""

import asyncio
import io
import json
import os
import wave
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from core.federation.schemas import MONEY_TYPES
from core.income import INCOME_TYPES
from core.intelligence import INTELLIGENCE_TYPES
from scripts.mock_muse import (
    DEVELOPMENT_TYPES,
    PLANNING_TYPES,
    development_records,
    lab_records,
    money_records,
    organize_records,
    planning_records,
    ORGANIZE_TYPES,
)

from server.api import create_app
from server.dashboard import DashboardSettings
from server.dashboard_store import token_digest
from server.muse_store import BridgeStore
from server.storage import Store
from server.tools import Toolbox

scratch = TemporaryDirectory(prefix="jarvis-browser-test-")
secret = b"12345678901234567890"
if os.environ.get("JARVIS_TEST_CONTROL") == "1":
    os.environ["JARVIS_SETUP_APP"] = "1"
    os.environ["JARVIS_MUSE_DEV"] = "1"
    os.environ["JARVIS_SUPPORT_DIR"] = scratch.name
    os.environ["JARVIS_AGE_BIN"] = str(Path(scratch.name) / "bin/age")
    os.environ["JARVIS_AGE_KEYGEN_BIN"] = str(Path(scratch.name) / "bin/age-keygen")


class Reply(httpx.AsyncByteStream):
    async def __aiter__(self):
        yield b'{"done":false,"message":{"content":"Local reply"}}\n'
        await asyncio.sleep(0.25)
        yield b'{"done":true,"message":{"content":" from Jarvis."}}\n'


class CaptureSpeech:
    def detector(self):
        return None

    async def transcribe(self, audio: bytes) -> str:
        assert len(audio) >= 8000 and len(audio) % 2 == 0
        if os.environ.get("JARVIS_TEST_SETUP") == "1":
            return "Jarvis, say hello."
        if os.environ.get("JARVIS_TEST_DEVELOPMENT") == "1":
            return (
                "I would check the logs, preserve evidence, and escalate according to the runbook."
            )
        return "Task: Check the workshop agenda."

    async def synthesize(self, text: str) -> bytes:
        assert text
        result = io.BytesIO()
        with wave.open(result, "wb") as audio:
            audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            audio.writeframes(bytes(8000))
        return result.getvalue()


def ollama(request):
    if request.url.path == "/api/tags":
        return httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]})
    payload = json.loads(request.content)
    message = payload["messages"][-1]
    if "untrusted_evidence" in message["content"]:
        assert "tools" not in payload
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "interpretations": [
                                {
                                    "text": "The published checklist provides a starting point for the pilot.",
                                    "references": [1],
                                }
                            ],
                        }
                    )
                }
            },
        )
    if "untrusted_posting" in message["content"]:
        assert "tools" not in payload
        return httpx.Response(
            200,
            json={
                "done": True,
                "message": {
                    "content": "I practiced risk assessment and documented audit evidence."
                },
            },
        )
    if "untrusted_email_summary" in message["content"]:
        assert "tools" not in payload
        return httpx.Response(
            200,
            json={"done": True, "message": {"content": "I can bring a printed worksheet."}},
        )
    if message["content"] == "Start a short review timer.":
        return httpx.Response(
            200,
            text=json.dumps(
                {
                    "done": True,
                    "message": {
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "timer_start",
                                    "arguments": {"title": "Review timer", "seconds": 1},
                                }
                            },
                        ]
                    },
                }
            )
            + "\n",
        )
    if message.get("images"):
        assert payload["model"] == "qwen2.5vl:7b"
        return httpx.Response(
            200, text='{"done":true,"message":{"content":"Image received by the vision model."}}\n'
        )
    return httpx.Response(200, stream=Reply())


store = Store(Path(scratch.name) / "jarvis.sqlite3")
bridge = BridgeStore(store, b"\x01" * 32)
bridge.issue("muse-browser", "muse", {"note"}, {"note"}, tasks=True)
with store.connect() as db:
    db.execute(
        "UPDATE bridge_sources SET token=? WHERE name='muse-browser'", (token_digest("v" * 43),)
    )
if os.environ.get("JARVIS_TEST_PLANNING") == "1":
    token = bridge.issue("muse-planning-browser", "muse", PLANNING_TYPES, set())
    rows = bridge.ingest(bridge.authorize(token), planning_records(datetime.now(timezone.utc)))
    assert all(row["status"] == "accepted" for row in rows)
if os.environ.get("JARVIS_TEST_DEVELOPMENT") == "1":
    token = bridge.issue("muse-development-browser", "muse", DEVELOPMENT_TYPES, set())
    rows = bridge.ingest(bridge.authorize(token), development_records(datetime.now(timezone.utc)))
    assert all(row["status"] == "accepted" for row in rows)
if os.environ.get("JARVIS_TEST_MONEY") == "1":
    token = bridge.issue("muse-money-browser", "muse", set(MONEY_TYPES), set())
    rows = bridge.ingest(bridge.authorize(token), money_records(datetime.now(timezone.utc)))
    assert all(row["status"] == "accepted" for row in rows)
if os.environ.get("JARVIS_TEST_LAB") == "1":
    kinds = set(INCOME_TYPES) | set(INTELLIGENCE_TYPES)
    token = bridge.issue("muse-lab-browser", "muse", kinds, set(), tasks=True)
    rows = bridge.ingest(bridge.authorize(token), lab_records(datetime.now(timezone.utc)))
    assert all(row["status"] == "accepted" for row in rows)
if os.environ.get("JARVIS_TEST_ORGANIZE") == "1":
    token = bridge.issue("muse-organize-browser", "muse", ORGANIZE_TYPES, set())
    rows = bridge.ingest(bridge.authorize(token), organize_records(datetime.now(timezone.utc)))
    assert all(row["status"] == "accepted" for row in rows)

app = create_app(
    dashboard=DashboardSettings(Path(os.environ["JARVIS_TEST_ASSETS"]), secret),
    toolbox=Toolbox(store),
    bridge=bridge,
    speech=CaptureSpeech(),
    ollama_transport=httpx.MockTransport(ollama),
    cloud_enabled=False,
)
