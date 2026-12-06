"""Signed-in voice and setup readiness checks for the browser client."""

import io
import struct
import wave
from pathlib import Path
from time import time

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from server.api import create_app
from server.dashboard import DashboardSettings
from server.dashboard_auth import STEP, totp
from server.dashboard_store import DashboardStore
from server.storage import Store
from server.tools import Toolbox
from server.voice import FRAME_SAMPLES

SECRET = b"12345678901234567890"
BASE = "http://127.0.0.1:8765"
PREFIX = "/v1/dashboard"


class Speech:
    def detector(self):
        return None

    async def transcribe(self, audio: bytes) -> str:
        assert len(audio) >= FRAME_SAMPLES * 4
        return "Jarvis, say hello."

    async def synthesize(self, text: str) -> bytes:
        assert text == "Hello."
        output = io.BytesIO()
        with wave.open(output, "wb") as recording:
            recording.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            recording.writeframes(bytes(3200))
        return output.getvalue()


def test_browser_voice_requires_session_and_streams_local_reply(tmp_path: Path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "icons").mkdir()
    store = Store(tmp_path / "jarvis.sqlite3")
    db = DashboardStore(store)

    def ollama(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]})
        return httpx.Response(200, text='{"message":{"content":"Hello."},"done":true}\n')

    app = create_app(
        toolbox=Toolbox(store),
        dashboard=DashboardSettings(tmp_path, SECRET),
        speech=Speech(),
        ollama_transport=httpx.MockTransport(ollama),
        cloud_enabled=False,
    )
    url = f"ws://127.0.0.1:8765{PREFIX}/voice"
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 32000)) as client:
        assert client.get(PREFIX + "/setup/status").status_code == 401
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(url, headers={"origin": BASE}),
        ):
            pytest.fail("Voice opened without a session")
        response = client.post(
            PREFIX + "/login",
            json={"code": totp(SECRET, int(time()) // STEP)},
            headers={"origin": BASE},
        )
        assert response.status_code == 200
        readiness = client.get(PREFIX + "/setup/status").json()
        assert readiness["model_server"] and readiness["fast_model_ready"]
        assert readiness["voice_ready"] and not readiness["bridge_ready"]
        with client.websocket_connect(url, headers={"origin": BASE}) as socket:
            assert socket.receive_json()["type"] == "listening"
            socket.send_text("start")
            assert socket.receive_json()["type"] == "wake"
            spoken = struct.pack(f"<{FRAME_SAMPLES}h", *([1500] * FRAME_SAMPLES))
            for _ in range(6):
                socket.send_bytes(spoken)
            socket.send_text("stop")
            assert socket.receive_json() == {"type": "transcript", "text": "say hello."}
            assert socket.receive_json()["type"] == "speaking"
            events = [socket.receive_json() for _ in range(4)]
            assert [item["type"] for item in events] == ["delta", "audio", "done", "listening"]
            assert events[0]["text"] == "Hello."
            assert events[1]["wav"]
            assert db.revoke_sessions("local") == 1
            socket.send_bytes(spoken)
            with pytest.raises(WebSocketDisconnect):
                socket.receive_json()
