import asyncio
import io
import json
import struct
import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from server.voice import FRAME_BYTES, FRAME_SAMPLES, LocalSpeech, VoiceTurn, run_voice

SPOKEN = struct.pack(f"<{FRAME_SAMPLES}h", *([1500] * FRAME_SAMPLES))
QUIET = bytes(FRAME_BYTES)


class FakeSpeech:
    def __init__(self, transcript):
        self.transcript = transcript
        self.spoken = []

    def detector(self):
        return None

    async def transcribe(self, _):
        return self.transcript

    async def synthesize(self, text):
        self.spoken.append(text)
        return b"test audio"


class FakeVoiceSocket:
    def __init__(self, frames):
        self.frames = iter(frames)
        self.events = []
        self.finished = asyncio.Event()

    async def accept(self):
        pass

    async def send_json(self, event):
        self.events.append(event)
        if event["type"] == "listening" and any(item["type"] == "done" for item in self.events):
            self.finished.set()

    async def receive(self):
        frame = next(self.frames, None)
        if frame is None:
            await asyncio.wait_for(self.finished.wait(), timeout=2)
            return {"type": "websocket.disconnect"}
        if isinstance(frame, str):
            return {"type": "websocket.receive", "text": frame}
        return {"type": "websocket.receive", "bytes": frame}


class VoiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_local_british_voice_creates_playable_wav(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "kokoro-v1.0.int8.onnx").touch()
            (directory / "voices-v1.0.bin").touch()
            speech = LocalSpeech(directory)

            class FakeKokoro:
                def create(self, text, *, voice, speed, lang):
                    self_outer.assertEqual(
                        (text, voice, speed, lang), ("Good evening.", "bm_george", 0.94, "en-gb")
                    )
                    return np.array([0.0, 0.5, -0.5], dtype=np.float32), 24000

            self_outer = self
            speech._kokoro = FakeKokoro()
            with patch("server.voice.disable_onnx_telemetry"):
                data = await speech.synthesize("Good evening.")
            with wave.open(io.BytesIO(data)) as audio:
                self.assertEqual(
                    (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()),
                    (1, 2, 24000),
                )
                self.assertEqual(audio.getnframes(), 3)

    async def test_relay_push_to_talk_sends_partial_and_final_transcripts(self):
        speech = FakeSpeech("What time is it?")
        socket = FakeVoiceSocket(["start", *([SPOKEN] * 26), "stop"])

        async def answer(prompt):
            self.assertEqual(prompt, "What time is it?")
            yield json.dumps({"type": "delta", "text": "Hello."})
            yield json.dumps({"type": "done", "model": "test"})

        await run_voice(socket, speech, answer)
        self.assertEqual(
            [event["type"] for event in socket.events[:4]],
            ["listening", "wake", "partial", "transcript"],
        )
        self.assertEqual(speech.spoken, ["Hello."])

    async def test_bare_wake_word_and_question(self):
        speech = FakeSpeech("Jarvis, what time is it?")
        turn = VoiceTurn(speech)
        results = [event async for event in turn.feed(SPOKEN * 6 + QUIET * 13)]
        self.assertEqual([event.type for event in results], ["wake", "transcript"])
        self.assertEqual(results[1].text, "what time is it?")

    async def test_unarmed_background_speech_does_not_invoke_chat(self):
        turn = VoiceTurn(FakeSpeech("Tell me the time"))
        self.assertEqual([event async for event in turn.feed(SPOKEN * 6 + QUIET * 13)], [])

    async def test_custom_wake_then_separate_question(self):
        turn = VoiceTurn(FakeSpeech("What time is it?"), lambda _: True)
        events = [event async for event in turn.feed(SPOKEN * 7 + QUIET * 13)]
        self.assertEqual([event.type for event in events], ["wake", "transcript"])
        self.assertEqual(events[1].text, "What time is it?")

    async def test_first_sentence_speaks_while_answer_is_streaming(self):
        speech = FakeSpeech("Jarvis, tell me something.")
        socket = FakeVoiceSocket([SPOKEN] * 6 + [QUIET] * 13)

        async def answer(prompt):
            self.assertEqual(prompt, "tell me something.")
            yield json.dumps({"type": "delta", "text": "First sentence. Second"})
            await asyncio.sleep(0)
            self.assertEqual(speech.spoken, ["First sentence."])
            yield json.dumps({"type": "delta", "text": " sentence."})
            yield json.dumps({"type": "done", "model": "test"})

        await run_voice(socket, speech, answer)
        self.assertEqual(speech.spoken, ["First sentence.", "Second sentence."])
        self.assertEqual(
            [event["type"] for event in socket.events],
            [
                "listening",
                "wake",
                "transcript",
                "speaking",
                "delta",
                "audio",
                "delta",
                "audio",
                "done",
                "listening",
            ],
        )
