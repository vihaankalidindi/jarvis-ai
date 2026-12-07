import {
  ArrowUp, CalendarClock, Clock3, ListTodo, Paperclip, Sparkles, Square, X,
} from "lucide-react";
import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import { type Approval, type ChatEvent, type Message, connect } from "./api";
import { VoiceAssistant } from "./VoiceAssistant";

const prompts = [
  { label: "Review my notes", text: "Review my local notes and highlight the next useful step.", icon: ListTodo },
  { label: "Plan my day", text: "Help me plan my day around my most important task.", icon: CalendarClock },
  { label: "Set a focus timer", text: "Set a 25-minute focus timer.", icon: Clock3 },
];

interface ChatProps {
  visible: boolean;
  history: Message[];
  approvals: Approval[];
  onProposal: (approval: Approval) => void;
  onDecision: (id: string, approved: boolean) => Promise<void>;
  voiceAvailable: boolean;
  onVoiceTurn: () => void;
}

export function Chat({ visible, history, approvals, onProposal, onDecision, voiceAvailable, onVoiceTurn }: ChatProps) {
  const [voiceMode, setVoiceMode] = useState(true);
  const [prompt, setPrompt] = useState("");
  const [route, setRoute] = useState("auto");
  const [image, setImage] = useState<{ name: string; data: string } | null>(null);
  const [readingImage, setReadingImage] = useState(false);
  const [messages, setMessages] = useState(history);
  const [busy, setBusy] = useState(false);
  const [decision, setDecision] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [model, setModel] = useState("");
  const socketRef = useRef<WebSocket | null>(null);
  const imageInput = useRef<HTMLInputElement>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => setMessages(history), [history]);
  useEffect(() => {
    if (visible && (messages.length || approvals.length)) end.current?.scrollIntoView({ block: "nearest" });
  }, [visible, messages, approvals]);
  useEffect(() => () => socketRef.current?.close(), []);

  function submit(text: string) {
    const question = text.trim();
    if (!question || socketRef.current || readingImage) return;
    setError("");
    setNotice("");
    setBusy(true);
    setPrompt("");
    const request = { prompt: question, intent: route, ...(image && { image: image.data }) };
    const name = image?.name;
    setImage(null);
    const next = Date.now();
    setMessages((items) => [...items,
      { id: next, role: "user", content: name ? question + "\n↳ " + name : question },
      { id: next + 1, role: "assistant", content: "" },
    ]);
    const socket = connect("/chat");
    socketRef.current = socket;
    let completed = false;
    let proposed = false;
    socket.onopen = () => socket.send(JSON.stringify(request));
    socket.onmessage = ({ data }) => {
      if (socketRef.current !== socket) return;
      const event = JSON.parse(data) as ChatEvent;
      if (event.type === "delta" && !(proposed && event.text.startsWith("Please confirm."))) {
        setMessages((items) => items.map((item) =>
          item.id === next + 1 ? { ...item, content: item.content + event.text } : item));
      } else if (event.type === "notice") {
        setNotice(event.message);
      } else if (event.type === "approval") {
        proposed = true;
        onProposal({ id: event.id, summary: event.summary, expires: Date.now() / 1000 + 300 });
      } else if (event.type === "error") {
        completed = true;
        setError(event.message);
      } else if (event.type === "done") {
        completed = true;
        setModel(event.model);
      }
    };
    socket.onclose = () => {
      if (socketRef.current !== socket) return;
      socketRef.current = null;
      setBusy(false);
      if (!completed) setError("The connection closed before Jarvis finished. Try your request again.");
    };
  }

  function stop() {
    socketRef.current?.close();
    socketRef.current = null;
    setBusy(false);
    setNotice("Response stopped.");
  }

  function attach(file: File | undefined) {
    if (!file) return;
    if (!["image/jpeg", "image/png"].includes(file.type) || file.size > 4_200_000) {
      setError("Choose a JPEG or PNG under 4.2 MB.");
      return;
    }
    setError("");
    setReadingImage(true);
    const reader = new FileReader();
    reader.onload = () => {
      setImage({ name: file.name, data: String(reader.result).split(",")[1] });
      setReadingImage(false);
    };
    reader.onerror = () => {
      setReadingImage(false);
      setError("Could not read that image.");
    };
    reader.readAsDataURL(file);
  }

  async function decide(id: string, approved: boolean) {
    setDecision(id);
    setError("");
    try {
      await onDecision(id, approved);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The decision could not be saved.");
    } finally {
      setDecision(null);
    }
  }

  function enter(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit(prompt);
    }
  }

  return (
    <section className="chat-panel panel min-w-0" hidden={!visible} aria-label="Conversation">
      <div className="chat-mode" role="group" aria-label="Conversation mode">
        <button type="button" aria-pressed={voiceMode} onClick={() => setVoiceMode(true)}>Voice</button>
        <button type="button" aria-pressed={!voiceMode} onClick={() => setVoiceMode(false)}>Text</button>
      </div>
      {voiceMode && visible && <VoiceAssistant available={voiceAvailable} onProposal={onProposal} onTurn={onVoiceTurn} />}
      <div className="chat-feed" role="log" aria-label="Chat messages">
        {messages.every((message) => !message.content) && (
          <div className="chat-empty">
            <div className="chat-glyph" aria-hidden="true"><img src="/icons/jarvis-ai-1254.png" alt="" /></div>
            <div className="chat-eyebrow">LOCAL INTELLIGENCE · READY TO ASSIST</div>
            <h2>Good to see you. What are we working on?</h2>
            <div className="suggestions" aria-label="Suggested requests">
              {prompts.map(({ label, text, icon: Icon }) => (
                <button type="button" key={label} onClick={() => submit(text)}>
                  <Icon size={17} strokeWidth={1.8} /> {label}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.filter((message) => message.content).map((message) => (
          <article key={message.id} className={"message " + message.role}>
            <span className="sr-only">{message.role === "user" ? "You" : "Jarvis"}</span>
            {message.role === "assistant" && (
              <span className="assistant-symbol" aria-hidden="true"><Sparkles size={16} /></span>
            )}
            <div className="message-content">{message.content}</div>
          </article>
        ))}
        {approvals.map((approval) => (
          <div key={approval.id} className="approval-card" role="group" aria-label="Action approval">
            <h3>Approval required</h3>
            <p>{approval.summary}</p>
            <div className="flex flex-wrap gap-2">
              <button disabled={busy || decision !== null} className="button secondary" onClick={() => void decide(approval.id, false)}>
                Decline
              </button>
              <button disabled={busy || decision !== null} className="button primary" onClick={() => void decide(approval.id, true)}>
                Approve
              </button>
            </div>
          </div>
        ))}
        {busy && <p className="chat-status" role="status">Jarvis is responding…</p>}
        {notice && <p className="chat-status" role="status">{notice}</p>}
        {error && <p className="chat-status error" role="alert">{error}</p>}
        <div ref={end} />
      </div>
      <form className="composer" hidden={voiceMode} onSubmit={(event: FormEvent) => { event.preventDefault(); submit(prompt); }}>
        <label className="sr-only" htmlFor="prompt">Ask Jarvis</label>
        <textarea id="prompt" placeholder="Ask Jarvis anything…" rows={2} value={prompt}
          onChange={(event) => setPrompt(event.target.value)} onKeyDown={enter} maxLength={8000} />
        {image && <div className="attached"><span>{image.name}</span><button
          type="button" aria-label="Remove attachment" onClick={() => setImage(null)}><X size={14} /></button></div>}
        <div className="composer-actions">
          <input type="file" hidden ref={imageInput} accept="image/jpeg,image/png" onChange={(event) => {
            attach(event.target.files?.[0]);
            event.target.value = "";
          }} />
          <button type="button" className="icon-button" aria-label="Attach image" title="Attach image"
            disabled={readingImage} onClick={() => imageInput.current?.click()}><Paperclip size={19} /></button>
          <select aria-label="Model route" value={route} onChange={(event) => setRoute(event.target.value)}>
            <option value="auto">Auto</option>
            <option value="fast">Fast</option>
            <option value="reasoning">Reasoning</option>
            <option value="code">Coding</option>
          </select>
          <span className="active-model" title={model}>{model}</span>
          {busy ? (
            <button type="button" className="send-button" aria-label="Stop response" onClick={stop}><Square size={16} /></button>
          ) : (
            <button className="send-button" type="submit" aria-label="Send message" disabled={!prompt.trim() || readingImage}>
              <ArrowUp size={22} strokeWidth={2.3} />
            </button>
          )}
        </div>
      </form>
    </section>
  );
}
