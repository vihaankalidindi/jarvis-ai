import base64
import io
import json
import os
import sys
import threading
import wave

from websockets.exceptions import ConnectionClosed, WebSocketException
from websockets.sync.client import connect

from server.local_ports import local_port
from server.voice import FRAME_SAMPLES, SAMPLE_RATE


def main() -> int:
    try:
        import sounddevice as sd
    except (ImportError, OSError):
        print("Install requirements-voice.txt and PortAudio to use the microphone.", file=sys.stderr)
        return 1

    busy = threading.Event()
    stopped = threading.Event()
    failure = threading.Event()
    try:
        port = local_port("JARVIS_PORT", 8765)
        with connect(f"ws://127.0.0.1:{port}/v1/voice", proxy=None, max_size=8_000_000, ping_timeout=90) as socket:
            def receive() -> None:
                try:
                    for message in socket:
                        event = json.loads(message)
                        match event["type"]:
                            case "listening":
                                busy.clear()
                                tip = "" if os.environ.get("JARVIS_SETUP_APP") else " Press Ctrl+C to stop."
                                print(f"Listening for Jarvis.{tip}", flush=True)
                            case "transcript":
                                print(f"You: {event['text']}", flush=True)
                            case "speaking":
                                busy.set()
                            case "audio":
                                data = io.BytesIO(base64.b64decode(event["wav"]))
                                with wave.open(data, "rb") as wav, sd.RawOutputStream(
                                    samplerate=wav.getframerate(), channels=wav.getnchannels(), dtype="int16",
                                ) as player:
                                    player.write(wav.readframes(wav.getnframes()))
                            case "notice" | "error":
                                print(event["message"], file=sys.stderr, flush=True)
                            case "approval":
                                print(f"{event['summary']}\nRun the terminal client with --approve {event['id']} to confirm.", flush=True)
                except (ConnectionClosed, OSError, ValueError, sd.PortAudioError) as exc:
                    print(f"Voice connection ended: {exc}", file=sys.stderr)
                    failure.set()
                finally:
                    stopped.set()

            listener = threading.Thread(target=receive, daemon=True)
            listener.start()
            with sd.RawInputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16") as mic:
                while not stopped.is_set():
                    frames, _ = mic.read(FRAME_SAMPLES)
                    if not busy.is_set():
                        socket.send(bytes(frames))
        return int(failure.is_set())
    except KeyboardInterrupt:
        return 130
    except (OSError, WebSocketException, sd.PortAudioError) as exc:
        print(f"Could not start voice chat: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
