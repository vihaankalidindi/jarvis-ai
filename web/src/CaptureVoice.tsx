/// <reference types="vite/client" />
import { Mic, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import processor from "./capture-processor.js?url&no-inline";
import { failureText, plan } from "./planning";

interface Recording {
  stream: MediaStream;
  context: AudioContext;
  worklet: AudioWorkletNode;
  chunks: Float32Array[];
  length: number;
}

const targetRate = 16_000;
const maxSeconds = 30;

function release(recording: Recording) {
  for (const track of recording.stream.getTracks()) track.stop();
  recording.worklet.port.onmessage = null;
  recording.worklet.disconnect();
  void recording.context.close();
}

function encode(recording: Recording) {
  const rate = recording.context.sampleRate / targetRate;
  const samples = new Float32Array(recording.length);
  let offset = 0;
  for (const chunk of recording.chunks) {
    samples.set(chunk, offset);
    offset += chunk.length;
  }
  const length = Math.min(targetRate * maxSeconds, Math.floor(samples.length / rate));
  const bytes = new Uint8Array(length * 2);
  const pcm = new DataView(bytes.buffer);
  for (let i = 0; i < length; i++) {
    const start = Math.floor(i * rate);
    const end = Math.min(samples.length, Math.max(start + 1, Math.floor((i + 1) * rate)));
    let sum = 0;
    for (let index = start; index < end; index++) sum += samples[index];
    const value = Math.max(-1, Math.min(1, sum / (end - start)));
    pcm.setInt16(i * 2, value < 0 ? value * 32768 : value * 32767, true);
  }
  let binary = "";
  for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return btoa(binary);
}

export function CaptureVoice({ update, disabled, label = "Record note" }: {
  update: (text: string) => void; disabled: boolean; label?: string;
}) {
  const [stage, setStage] = useState<"idle" | "starting" | "recording" | "transcribing">("idle");
  const [error, setError] = useState("");
  const current = useRef<Recording | null>(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (current.current) release(current.current);
      current.current = null;
    };
  }, []);

  async function finish() {
    const recording = current.current;
    if (!recording) return;
    current.current = null;
    release(recording);
    setStage("transcribing");
    setError("");
    try {
      const result = await plan<{ text: string }>("/transcribe", { pcm: encode(recording) });
      if (!mounted.current) return;
      if (result.text) update(result.text);
      else setError("Whisper did not hear any words. Try again.");
    } catch (failure) {
      if (mounted.current) setError(failureText(failure, "Could not transcribe the recording."));
    } finally {
      if (mounted.current) setStage("idle");
    }
  }

  async function start() {
    setError("");
    setStage("starting");
    let stream: MediaStream | null = null;
    let context: AudioContext | null = null;
    try {
      context = new AudioContext();
      await context.resume();
      stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } });
      await context.audioWorklet.addModule(processor);
      if (!mounted.current) {
        stream.getTracks().forEach((track) => track.stop());
        await context.close();
        return;
      }
      const worklet = new AudioWorkletNode(context, "jarvis-capture");
      const recording = { stream, context, worklet, chunks: [], length: 0 } as Recording;
      current.current = recording;
      worklet.port.onmessage = ({ data }: MessageEvent<Float32Array>) => {
        if (current.current !== recording) return;
        recording.chunks.push(data);
        recording.length += data.length;
        if (recording.length >= recording.context.sampleRate * maxSeconds) void finish();
      };
      context.createMediaStreamSource(stream).connect(worklet);
      worklet.connect(context.destination);
      setStage("recording");
    } catch {
      current.current = null;
      stream?.getTracks().forEach((track) => track.stop());
      if (context) void context.close();
      if (mounted.current) {
        setError("Could not start the microphone. Check browser permissions.");
        setStage("idle");
      }
    }
  }

  if (!navigator.mediaDevices?.getUserMedia || !("AudioWorkletNode" in window)) return null;
  const recording = stage === "recording";
  return <div className="capture-voice">
    <button type="button" className={`button secondary ${recording ? "recording" : ""}`}
      disabled={disabled || stage === "starting" || stage === "transcribing"}
      onClick={() => void (recording ? finish() : start())}>
      {recording ? <Square size={15} /> : <Mic size={15} />}
      {recording ? "Stop recording" : stage === "starting" ? "Opening microphone…" : stage === "transcribing" ? "Transcribing…" : label}
    </button>
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}
