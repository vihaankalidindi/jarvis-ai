/// <reference types="vite/client" />
import { Mic, MicOff, Volume2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import processor from "./capture-processor.js?url&no-inline";
import { type Approval } from "./api";

type Session = {
  socket: WebSocket;
  stream: MediaStream;
  context: AudioContext;
  worklet: AudioWorkletNode;
  active: boolean;
  muted: boolean;
  position: number;
  samples: number[];
  playback: Promise<void>;
};

function release(session: Session) {
  session.active = false;
  session.socket.close();
  session.worklet.port.onmessage = null;
  session.worklet.disconnect();
  session.stream.getTracks().forEach((track) => track.stop());
  void session.context.close();
}

function sendSamples(session: Session, chunk: Float32Array) {
  const step = session.context.sampleRate / 16000;
  while (session.position < chunk.length) {
    session.samples.push(chunk[Math.floor(session.position)]);
    session.position += step;
  }
  session.position -= chunk.length;
  while (session.samples.length >= 1280) {
    const frame = new ArrayBuffer(2560);
    const pcm = new DataView(frame);
    for (let index = 0; index < 1280; index++) {
      const sample = Math.max(-1, Math.min(1, session.samples[index]));
      pcm.setInt16(index * 2, sample < 0 ? sample * 32768 : sample * 32767, true);
    }
    session.samples.splice(0, 1280);
    if (session.socket.readyState === WebSocket.OPEN && session.socket.bufferedAmount < 128000) {
      session.socket.send(frame);
    }
  }
}

async function play(session: Session, wav: string) {
  const binary = atob(wav);
  const bytes = Uint8Array.from(binary, (character) => character.charCodeAt(0));
  const buffer = await session.context.decodeAudioData(bytes.buffer);
  if (!session.active) return;
  const source = session.context.createBufferSource();
  source.buffer = buffer;
  source.connect(session.context.destination);
  await new Promise<void>((resolve) => {
    source.onended = () => resolve();
    source.start();
  });
}

export function VoiceAssistant({ available, onProposal, onTurn }: {
  available: boolean;
  onProposal: (approval: Approval) => void;
  onTurn: () => void;
}) {
  const [listening, setListening] = useState(false);
  const [status, setStatus] = useState("Voice is ready when listening is on.");
  const [transcript, setTranscript] = useState("");
  const [reply, setReply] = useState("");
  const [voice, setVoice] = useState("jarvis");
  const session = useRef<Session | null>(null);

  function stop(message = "Listening is off.") {
    if (session.current) release(session.current);
    session.current = null;
    setListening(false);
    setStatus(message);
  }

  useEffect(() => () => {
    if (session.current) release(session.current);
    session.current = null;
  }, []);

  async function start() {
    if (session.current || !available) return;
    setStatus("Opening microphone…");
    let stream: MediaStream | null = null;
    let context: AudioContext | null = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true } });
      context = new AudioContext({ sampleRate: 16000 });
      await context.resume();
      await context.audioWorklet.addModule(processor);
      const worklet = new AudioWorkletNode(context, "jarvis-capture");
      const url = new URL("/v1/dashboard/voice", window.location.href);
      url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
      url.searchParams.set("voice_name", voice);
      const socket = new WebSocket(url);
      const current: Session = {
        socket, stream, context, worklet, active: true, muted: true,
        position: 0, samples: [], playback: Promise.resolve(),
      };
      session.current = current;
      worklet.port.onmessage = ({ data }: MessageEvent<Float32Array>) => {
        if (current.active && !current.muted) sendSamples(current, data);
      };
      context.createMediaStreamSource(stream).connect(worklet);
      worklet.connect(context.destination);
      socket.onmessage = ({ data }) => {
        if (!current.active) return;
        const event = JSON.parse(String(data)) as {
          type: string; text?: string; message?: string; wav?: string; id?: string; summary?: string;
        };
        switch (event.type) {
          case "listening":
            setStatus("Listening for Jarvis");
            void current.playback.then(() => { if (current.active) current.muted = false; });
            break;
          case "wake": setStatus("Speak now"); setTranscript(""); setReply(""); break;
          case "partial": case "transcript": setTranscript(event.text ?? ""); break;
          case "speaking": current.muted = true; setStatus("Answering"); break;
          case "delta": setReply((previous) => previous + (event.text ?? "")); break;
          case "audio":
            if (event.wav) current.playback = current.playback
              .then(() => play(current, event.wav!))
              .catch(() => { if (current.active) setStatus("Could not play the local voice."); });
            break;
          case "approval":
            if (event.id && event.summary) onProposal({ id: event.id, summary: event.summary, expires: Date.now() / 1000 + 300 });
            break;
          case "done": onTurn(); break;
          case "notice": setStatus(event.message ?? ""); break;
          case "error": stop(event.message ?? "Speech failed."); break;
        }
      };
      socket.onerror = () => { if (current.active) setStatus("Voice connection failed. Check the server."); };
      socket.onclose = () => { if (current.active) { stop(); setStatus("Voice connection closed. Start listening again."); } };
      setListening(true);
    } catch {
      stream?.getTracks().forEach((track) => track.stop());
      if (context) void context.close();
      setStatus("Could not start the microphone. Check browser permissions and HTTPS.");
    }
  }

  const supported = !!navigator.mediaDevices?.getUserMedia && "AudioWorkletNode" in window;
  return <div className="voice-assistant" aria-label="Voice assistant">
    <div className="voice-head"><Mic size={18} /><strong>Speak with Jarvis</strong><span>Wake word: “Jarvis”</span></div>
    <div className="voice-controls">
      <button type="button" className="button primary" disabled={!available || !supported}
        onClick={() => void (listening ? stop() : start())}>
        {listening ? <MicOff size={16} /> : <Mic size={16} />}
        {listening ? "Stop listening" : "Start listening"}
      </button>
      <label>Voice <select value={voice} disabled={listening} onChange={(event) => setVoice(event.target.value)}>
        <option value="jarvis">Jarvis · British</option><option value="lessac">Lessac</option><option value="amy">Amy, if installed</option>
      </select></label>
    </div>
    <p role="status">{!available ? "Install local Whisper and Kokoro on the server to enable voice." : !supported ? "Use a secure browser with microphone and AudioWorklet support." : status}</p>
    {transcript && <p><strong>You:</strong> {transcript}</p>}
    {reply && <p><Volume2 size={15} aria-label="Jarvis" /> {reply}</p>}
  </div>;
}
