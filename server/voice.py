import asyncio
import base64
import io
import json
import os
import re
import wave
from array import array
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from fastapi import WebSocket, WebSocketDisconnect

SAMPLE_RATE = 16_000
FRAME_SAMPLES = 1280
FRAME_BYTES = FRAME_SAMPLES * 2
WAKE_WORD = re.compile(r"^\s*(?:hey[, ]+)?jarvis\b[\s,.!?]*", re.IGNORECASE)
SENTENCE_END = re.compile(r"[.!?](?=\s)")


class Speech(Protocol):
    async def transcribe(self, audio: bytes) -> str: ...
    async def synthesize(self, text: str) -> bytes: ...
    def detector(self) -> Callable[[bytes], bool] | None: ...


def disable_onnx_telemetry() -> None:
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_OFFLINE"] = "1"
    from onnxruntime import disable_telemetry_events

    disable_telemetry_events()


class LocalSpeech:
    def __init__(self, directory: Path):
        self.directory = directory
        self._whisper = None
        self._piper = {}
        self._kokoro = None
        self._lock = asyncio.Lock()

    @classmethod
    def configured(cls) -> "LocalSpeech | None":
        directory = os.environ.get("JARVIS_VOICE_DIR")
        return cls(Path(directory).expanduser()) if directory else None

    def _transcribe(self, audio: bytes) -> str:
        disable_onnx_telemetry()
        import numpy as np
        from faster_whisper import WhisperModel

        if self._whisper is None:
            model = self.directory / "whisper"
            if not (model / "model.bin").is_file():
                raise FileNotFoundError("Install the local Whisper model first.")
            self._whisper = WhisperModel(
                str(model), device="cpu", compute_type="int8", local_files_only=True
            )
        samples = np.frombuffer(audio, dtype="<i2").astype(np.float32) / 32768
        segments, _ = self._whisper.transcribe(samples, language="en", beam_size=1)
        return " ".join(segment.text.strip() for segment in segments).strip()

    async def transcribe(self, audio: bytes) -> str:
        async with self._lock:
            return await asyncio.to_thread(self._transcribe, audio)

    def _synthesize(self, text: str, voice_name: str) -> bytes:
        disable_onnx_telemetry()
        if voice_name == "jarvis":
            model = self.directory / "kokoro-v1.0.int8.onnx"
            voices = self.directory / "voices-v1.0.bin"
            if not model.is_file() or not voices.is_file():
                raise FileNotFoundError(
                    "Install the local Kokoro voice with scripts.install_voice first."
                )
            if self._kokoro is None:
                from kokoro_onnx import Kokoro

                self._kokoro = Kokoro(str(model), str(voices))
            samples, sample_rate = self._kokoro.create(
                text, voice="bm_george", speed=0.94, lang="en-gb"
            )
            import numpy as np

            pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
            output = io.BytesIO()
            with wave.open(output, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(sample_rate)
                wav.writeframes(pcm.tobytes())
            return output.getvalue()
        from piper import PiperVoice

        name = "amy" if voice_name == "amy" and (self.directory / "amy.onnx").is_file() else "voice"
        if name not in self._piper:
            self._piper[name] = PiperVoice.load(self.directory / f"{name}.onnx")
        output = io.BytesIO()
        with wave.open(output, "wb") as wav:
            self._piper[name].synthesize_wav(text, wav)
        return output.getvalue()

    async def synthesize(self, text: str, voice_name: str = "jarvis") -> bytes:
        async with self._lock:
            return await asyncio.to_thread(self._synthesize, text, voice_name)

    def detector(self) -> Callable[[bytes], bool] | None:
        model = self.directory / "jarvis.onnx"
        if not model.is_file():
            return None
        disable_onnx_telemetry()
        import numpy as np
        from openwakeword.model import Model

        wake = Model(
            wakeword_models=[str(model)],
            inference_framework="onnx",
            melspec_model_path=str(self.directory / "melspectrogram.onnx"),
            embedding_model_path=str(self.directory / "embedding_model.onnx"),
        )

        def detect(frame: bytes) -> bool:
            scores = wake.predict(np.frombuffer(frame, dtype="<i2"))
            if max(scores.values(), default=0) >= 0.6:
                wake.reset()
                return True
            return False

        return detect


@dataclass(frozen=True)
class VoiceEvent:
    type: str
    text: str = ""


class VoiceTurn:
    """Frames are 80 ms of mono, signed 16-bit little-endian PCM."""

    def __init__(self, speech: Speech, wake: Callable[[bytes], bool] | None = None):
        self.speech = speech
        self.wake = wake
        self.pending = bytearray()
        self.audio: list[bytes] = []
        self.armed = False
        self.silence = 0

    def arm(self) -> None:
        self.audio.clear()
        self.silence = 0
        self.armed = True

    async def finish(self) -> list[VoiceEvent]:
        audio = b"".join(self.audio)
        armed = self.armed
        self.audio.clear()
        self.silence = 0
        self.armed = False
        if len(audio) < FRAME_BYTES * 2:
            return [VoiceEvent("listening")] if armed else []
        text = (await self.speech.transcribe(audio)).strip()
        match = WAKE_WORD.match(text)
        if armed:
            prompt = text[match.end() :] if match else text
            return [VoiceEvent("transcript", prompt)] if prompt else [VoiceEvent("listening")]
        if match:
            prompt = text[match.end() :]
            if prompt:
                return [VoiceEvent("wake"), VoiceEvent("transcript", prompt)]
            self.arm()
            return [VoiceEvent("wake")]
        return []

    async def feed(self, audio: bytes) -> AsyncIterator[VoiceEvent]:
        self.pending.extend(audio)
        while len(self.pending) >= FRAME_BYTES:
            frame = bytes(self.pending[:FRAME_BYTES])
            del self.pending[:FRAME_BYTES]
            if not self.armed and self.wake is not None:
                if await asyncio.to_thread(self.wake, frame):
                    self.arm()
                    yield VoiceEvent("wake")
                    continue

            samples = array("h", frame)
            active = sum(sample * sample for sample in samples) > len(samples) * 350**2
            self.silence = 0 if active else self.silence + 1
            if self.audio or active:
                self.audio.append(frame)
            if self.silence >= (13 if self.audio else 100) or len(self.audio) >= 250:
                for result in await self.finish():
                    yield result
            elif len(self.audio) >= 25 and len(self.audio) % 25 == 0:
                partial = (await self.speech.transcribe(b"".join(self.audio))).strip()
                match = WAKE_WORD.match(partial)
                if not self.armed and match:
                    self.armed = True
                    yield VoiceEvent("wake")
                if match:
                    partial = partial[match.end() :]
                if self.armed and partial:
                    yield VoiceEvent("partial", partial)


class Sentences:
    def __init__(self):
        self.text = ""

    def append(self, text: str) -> list[str]:
        self.text += text
        chunks = []
        while match := SENTENCE_END.search(self.text):
            chunks.append(self.text[: match.end()].strip())
            self.text = self.text[match.end() :].lstrip()
        return chunks


async def run_voice(
    socket: WebSocket,
    speech: Speech,
    answer: Callable[[str], AsyncIterator[str]],
    *,
    voice_name: str = "jarvis",
    authorized: Callable[[], Awaitable[bool]] | None = None,
) -> None:
    await socket.accept()
    response_task: asyncio.Task | None = None

    async def speech_error() -> None:
        await socket.send_json(
            {"type": "error", "message": "Local speech failed. Check the installed voice models."}
        )
        await socket.close(code=1011)

    try:
        turn = VoiceTurn(speech, await asyncio.to_thread(speech.detector))
        await socket.send_json({"type": "listening"})

        async def speak(text: str) -> None:
            if text.strip():
                wav = (
                    await speech.synthesize(text, voice_name)
                    if isinstance(speech, LocalSpeech)
                    else await speech.synthesize(text)
                )
                await socket.send_json(
                    {"type": "audio", "wav": base64.b64encode(wav).decode("ascii")}
                )

        async def reply(prompt: str) -> None:
            buffer = Sentences()
            try:
                async for line in answer(prompt):
                    if authorized is not None and not await authorized():
                        await socket.close(code=1008)
                        return
                    response = json.loads(line)
                    if response["type"] == "done":
                        await speak(buffer.text)
                    await socket.send_json(response)
                    if response["type"] == "notice":
                        await speak(response["message"])
                    elif response["type"] == "delta":
                        for sentence in buffer.append(response["text"]):
                            await speak(sentence)
                await socket.send_json({"type": "listening"})
            except WebSocketDisconnect:
                return
            except (ImportError, OSError, ValueError, RuntimeError):
                await speech_error()

        async def publish(voice: VoiceEvent) -> None:
            nonlocal response_task
            await socket.send_json({"type": voice.type, "text": voice.text})
            if voice.type == "transcript":
                await socket.send_json({"type": "speaking"})
                turn.pending.clear()
                response_task = asyncio.create_task(reply(voice.text))

        while True:
            message = await socket.receive()
            if message["type"] == "websocket.disconnect":
                return
            if authorized is not None and not await authorized():
                await socket.close(code=1008)
                return
            if response_task is not None:
                if not response_task.done():
                    continue
                await response_task
                response_task = None
            if (audio := message.get("bytes")) is not None:
                if len(audio) > SAMPLE_RATE * 2 or len(audio) % 2:
                    await socket.close(code=1009)
                    return
                async for voice in turn.feed(audio):
                    await publish(voice)
            elif message.get("text") == "start":
                turn.pending.clear()
                turn.arm()
                await socket.send_json({"type": "wake"})
            elif message.get("text") == "stop":
                for voice in await turn.finish():
                    await publish(voice)
    except WebSocketDisconnect:
        return
    except (ImportError, OSError, ValueError, RuntimeError):
        await speech_error()
    finally:
        if response_task is not None:
            response_task.cancel()
            with suppress(asyncio.CancelledError, WebSocketDisconnect, OSError, RuntimeError):
                await response_task
