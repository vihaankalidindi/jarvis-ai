import {
  ArrowRight, Bell, BriefcaseBusiness, CalendarDays, Check, ChevronRight, CircleDollarSign, Clock3, Database, FlaskConical, LogOut, MessageSquare, Settings2, ShieldCheck, SquarePen, Target, Users,
} from "lucide-react";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { type Approval, type Capture, type DashboardState, type Reminder, RequestError, connect, request } from "./api";
import { Chat } from "./Chat";
import { Briefing } from "./Briefing";
import { CaptureInboxPanel } from "./CaptureInbox";
import { CaptureVoice } from "./CaptureVoice";
import { Development } from "./Development";
import { GoalsPanel, type GoalsTab } from "./Goals";
import { Lab, type LabTab } from "./Lab";
import { MoneyPanel } from "./Money";
import { Organize } from "./Organize";
import { Sources } from "./Sources";
import { SetupGuide } from "./SetupGuide";
import "./styles.css";
import "./console.css";

const routes = [
  { key: "today", label: "Today", icon: CalendarDays },
  { key: "chat", label: "Chat", icon: MessageSquare },
  { key: "capture", label: "Capture", icon: SquarePen },
  { key: "goals", label: "Goals", icon: Target },
  { key: "career", label: "Career", icon: BriefcaseBusiness },
  { key: "money", label: "Money", icon: CircleDollarSign },
  { key: "lab", label: "Lab", icon: FlaskConical },
  { key: "organize", label: "Organize", icon: Users },
  { key: "reminders", label: "Reminders", icon: Bell },
  { key: "sources", label: "Sources", icon: Database },
  { key: "setup", label: "Setup", icon: Settings2 },
] as const;
type View = typeof routes[number]["key"];

function Brand() {
  return <span className="brand"><img src="/icons/jarvis-ai-1254.png" alt="" width={35} height={35} /> Jarvis</span>;
}

function SignIn({ offline, loading, onSignIn, retry }: {
  offline: boolean; loading: boolean; onSignIn: () => Promise<void>; retry: () => void;
}) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (code.length !== 6) return;
    setBusy(true);
    setError("");
    try {
      await request("/login", { code });
      await onSignIn();
    } catch (failure) {
      setCode("");
      setError(failure instanceof RequestError ? failure.message : "Could not reach Jarvis. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="sign-in">
      <div className="sign-in-card panel">
        <Brand />
        {loading ? <p role="status">Connecting to Jarvis…</p> : offline ? (
          <>
            <h1>Jarvis is offline</h1>
            <p>Reconnect to your Jarvis server to open your workspace.</p>
            <button className="button primary sign-in-button" onClick={retry}>Try again <ArrowRight size={17} /></button>
          </>
        ) : (
          <>
            <h1>Sign in to Jarvis</h1>
            <p>Enter the six-digit code from your authenticator.</p>
            <form onSubmit={(event) => void submit(event)}>
              <label htmlFor="code">Authenticator code</label>
              <input id="code" inputMode="numeric" autoComplete="one-time-code" placeholder="000000"
                value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))}
                pattern="[0-9]{6}" required />
              {error && <p className="error" role="alert">{error}</p>}
              <button className="button primary sign-in-button" type="submit" disabled={busy || code.length !== 6}>
                {busy ? "Signing in…" : "Sign in"} <ArrowRight size={17} />
              </button>
            </form>
          </>
        )}
      </div>
    </main>
  );
}

function CapturePanel({ captures, onSave, voice }: { captures: Capture[]; onSave: () => Promise<void>; voice: boolean }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState("");
  const requestId = useRef("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !text.trim()) return;
    setBusy(true);
    setError("");
    requestId.current ||= crypto.randomUUID();
    try {
      await request("/capture", { text, request_id: requestId.current });
      setText("");
      setSaved(true);
      requestId.current = "";
      await onSave();
    } catch (failure) {
      setError(failure instanceof RequestError ? failure.message : "Could not sync the capture list. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel side-panel capture-panel" aria-labelledby="capture-heading">
      <div className="section-heading">
        <span className="section-icon capture-icon" aria-hidden="true"><SquarePen size={19} strokeWidth={1.8} /></span>
        <h2 id="capture-heading">Quick capture</h2>
      </div>
      <form onSubmit={(event) => void submit(event)}>
        <label className="sr-only" htmlFor="capture">Capture a note</label>
        <textarea id="capture" rows={4} value={text} maxLength={4000} disabled={busy}
          placeholder="A thought, a task, or a note to keep…" onChange={(event) => {
            requestId.current = "";
            setText(event.target.value);
            setSaved(false);
          }} />
        {voice && <CaptureVoice disabled={busy} update={(transcript) => {
          requestId.current = "";
          setText((previous) => [previous, transcript].filter(Boolean).join("\n").slice(0, 4000));
          setSaved(false);
        }} />}
        <button type="submit" className="button primary capture-submit" disabled={busy || !text.trim()}>
          {busy ? "Saving…" : "Save note"} <ArrowRight size={16} />
        </button>
        {saved && <p className="saved" role="status"><Check size={15} /> Note saved</p>}
        {error && <p className="error" role="alert">{error}</p>}
      </form>
      {captures.length > 0 && (
        <div className="recent">
          <h3>Recent captures</h3>
          {captures.map((capture) => (
            <details key={capture.id}>
              <summary><span>{capture.body.split("\n", 1)[0]}</span><ChevronRight size={15} /></summary>
              <p>{capture.body}</p>
            </details>
          ))}
        </div>
      )}
    </section>
  );
}

const date = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

function ReminderPanel({ items }: { items: Reminder[] }) {
  const [permission, setPermission] = useState(() => "Notification" in window ? Notification.permission : null);
  const due = items.filter((item) => item.ready).slice(-10).reverse();
  const upcoming = items.filter((item) => !item.ready);

  return (
    <section className="panel side-panel reminders-panel" aria-labelledby="reminders-heading">
      <div className="section-heading">
        <span className="section-icon reminder-icon" aria-hidden="true"><Bell size={19} strokeWidth={1.8} /></span>
        <h2 id="reminders-heading">Reminders</h2>
      </div>
      {items.length ? (
        <ul className="reminder-list">
          {[...due, ...upcoming].map((item) => (
            <li key={item.id} className={item.ready ? "ready" : ""}>
              <Clock3 size={17} strokeWidth={1.8} />
              <div><strong>{item.title}</strong><span>{item.ready ? "Due · " : ""}{date.format(item.due * 1000)}</span></div>
            </li>
          ))}
        </ul>
      ) : (
        <div className="reminder-empty"><Clock3 size={18} /> No reminders scheduled.</div>
      )}
      {permission === "default" && <button className="button secondary alert-button"
        onClick={() => void Notification.requestPermission().then(setPermission)}>Enable device alerts</button>}
    </section>
  );
}

function Workspace({ initial, exit }: { initial: DashboardState; exit: () => void }) {
  const [state, setState] = useState(initial);
  const link = new URLSearchParams(location.search);
  const [view, setView] = useState<View>(() => {
    const requested = link.get("view");
    return requested === "today" || requested === "goals" || requested === "money" || requested === "lab" || requested === "organize" || requested === "setup" ? requested : "chat";
  });
  const [goalsTab, selectGoals] = useState<GoalsTab>(link.get("tab") === "reviews" ? "reviews" : "objectives");
  const [labTab, selectLab] = useState<LabTab>(link.get("tab") === "intelligence" ? "intelligence" : "income");
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState("");
  const notified = useRef(new Set(initial.reminders.filter((item) => item.ready).map((item) => item.id)));

  useEffect(() => {
    let stopped = false;
    let socket: WebSocket | undefined;
    let timer: number | undefined;
    function start() {
      socket = connect("/reminders");
      socket.onopen = () => setConnected(true);
      socket.onmessage = ({ data }) => {
        const message = JSON.parse(data) as { type: string; items: Reminder[] };
        if (message.type !== "reminders") return;
        setState((previous) => ({ ...previous, reminders: message.items }));
        for (const item of message.items) {
          if (!item.ready || notified.current.has(item.id)) continue;
          notified.current.add(item.id);
          if ("Notification" in window && Notification.permission === "granted" && "serviceWorker" in navigator) {
            const briefing = item.kind === "briefing";
            const review = item.kind === "weekly_review";
            const money = item.kind === "money_review";
            const title = briefing ? "Jarvis daily briefing" : review ? "Jarvis weekly review" : "Jarvis reminder";
            const body = briefing ? "Open Today to see your plan." : review ? "Open Jarvis to review your week." : "A reminder is due.";
            void navigator.serviceWorker.getRegistration().then((registration) => registration?.showNotification(
              title, { body, tag: "jarvis-" + item.id, data: { view: briefing ? "today" : review ? "review" : money ? "money" : "chat" } },
            )).catch(() => undefined);
          }
        }
      };
      socket.onclose = async () => {
        if (stopped) return;
        setConnected(false);
        try {
          await request<DashboardState>("/state");
        } catch (failure) {
          if (failure instanceof RequestError && failure.status === 401) {
            exit();
            return;
          }
        }
        if (!stopped) timer = window.setTimeout(start, 5000);
      };
    }
    start();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      socket?.close();
    };
  }, [exit]);

  function propose(approval: Approval) {
    setState((previous) => ({ ...previous, approvals: [...previous.approvals, approval] }));
  }

  async function decide(id: string, approved: boolean) {
    try {
      await request("/approvals/" + id, { approved });
    } finally {
      await request<DashboardState>("/state").then(setState);
    }
  }

  async function refreshCaptures() {
    const fresh = await request<DashboardState>("/state");
    setState((previous) => ({ ...previous, captures: fresh.captures }));
  }

  async function logout() {
    try {
      await request("/logout", {});
      exit();
    } catch (failure) {
      if (failure instanceof RequestError && failure.status === 401) exit();
      else setError("Could not sign out. Check your connection and try again.");
    }
  }

  const heading = {
    today: "Today", chat: "Chat", capture: "Quick capture", goals: "Goals",
    career: "Career and skills", money: "Money", lab: "Income and intelligence", organize: "Time and relationships", reminders: "Reminders", sources: "Data sources", setup: "Setup",
  }[view];
  return (
    <div className="workspace">
      <aside className="sidebar">
        <div className="sidebar-brand"><Brand /></div>
        <nav aria-label="Workspace">
          {routes.filter(({ key }) => key !== "sources" || state.muse_bridge).map(({ key, label, icon: Icon }) => (
            <button key={key} className={view === key ? "active" : ""} aria-current={view === key ? "page" : undefined}
              onClick={() => setView(key)}><Icon size={20} strokeWidth={1.8} /><span>{label}</span></button>
          ))}
        </nav>
        <div className="sidebar-session"><ShieldCheck size={16} /> Private workspace</div>
      </aside>
      <main className="workspace-main">
        <header className="toolbar">
          <div className="mobile-brand"><Brand /></div>
          <div className="toolbar-title"><span className="eyebrow">JARVIS / PRIVATE INTELLIGENCE</span><h1>{heading}</h1></div>
          <div className="toolbar-actions">
            <span className="connection" role="status"><i className={connected ? "connected" : ""} aria-hidden="true" />
              {connected ? "Connected" : "Reconnecting"}</span>
            <button type="button" className="icon-button logout" onClick={() => void logout()}
              aria-label="Sign out" title="Sign out"><LogOut size={19} strokeWidth={1.8} /></button>
          </div>
        </header>
        {error && <p className="error workspace-error" role="alert">{error}</p>}
        <div className={"workspace-grid view-" + view}>
          <Chat visible={view === "chat"} history={state.history} approvals={state.approvals}
            onProposal={propose} onDecision={decide} voiceAvailable={!!state.voice_capture}
            onVoiceTurn={() => { void request<DashboardState>("/state").then(setState).catch(() => setConnected(false)); }} />
          <aside className="workspace-panels" aria-label="Notes and reminders">
            <CapturePanel captures={state.captures} onSave={refreshCaptures} voice={view === "capture" && !!state.voice_capture} />
            <ReminderPanel items={state.reminders} />
          </aside>
          {view === "sources" && <Sources />}
          {view === "today" && <Briefing openGoals={(tab) => {
            selectGoals(tab || "objectives");
            setView("goals");
          }} openIntelligence={state.muse_bridge ? () => {
            selectLab("intelligence");
            setView("lab");
          } : undefined} />}
          {view === "goals" && <GoalsPanel tab={goalsTab} select={selectGoals} />}
          {view === "career" && <Development voice={!!state.voice_capture} />}
          {view === "money" && <MoneyPanel available={!!state.muse_bridge} />}
          {view === "lab" && <Lab active={labTab} select={selectLab} available={!!state.muse_bridge}
            openSources={() => setView("sources")} />}
          {view === "organize" && <Organize available={!!state.muse_bridge} />}
          {view === "setup" && <SetupGuide />}
          {view === "capture" && <CaptureInboxPanel revision={state.captures[0]?.id} muse={!!state.muse_bridge} />}
        </div>
      </main>
    </div>
  );
}

function App() {
  const [data, setData] = useState<DashboardState | null>(null);
  const [loading, setLoading] = useState(true);
  const [offline, setOffline] = useState(false);
  const exit = useCallback(() => setData(null), []);
  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await request<DashboardState>("/state"));
      setOffline(false);
    } catch (failure) {
      setData(null);
      setOffline(!(failure instanceof RequestError && failure.status === 401));
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  return data ? <Workspace initial={data} exit={exit} /> :
    <SignIn loading={loading} offline={offline} onSignIn={load} retry={() => void load()} />;
}

createRoot(document.getElementById("root")!).render(<App />);
if ("serviceWorker" in navigator) {
  void navigator.serviceWorker.register("/sw.js").catch(() => undefined);
}
