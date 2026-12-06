import { AlertCircle, ArrowDownToLine, Check, Clock3, Database, FileInput, ListChecks, RefreshCw } from "lucide-react";
import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";
import { request } from "./api";

interface Counts {
  type: string;
  count: number;
  stale: number;
  aging: number;
  last_sync: number;
}

interface Source {
  name: string;
  kind: string;
  status: string;
  writes: string[];
  tasks: boolean;
  types: Counts[];
}

interface Want {
  id: string;
  source: string;
  type: string;
  filters: Record<string, unknown>;
  status: string;
  priority: number;
  max_age_seconds: number;
}

interface Task {
  id: string;
  source: string;
  kind: string;
  expected_type: string;
  deadline: number;
  status: string;
  instructions: string;
}

interface BridgeState {
  health: string;
  sources: Source[];
  quarantine: Array<{ id: number; source: string; type: string | null; message: string; at: number }>;
  wants: Want[];
  tasks: Task[];
  types: Array<{ name: string; domain: string }>;
}

interface Preview {
  payload: Record<string, unknown>;
  type: string;
}

const formatTime = new Intl.DateTimeFormat(undefined, {
  month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
});

function name(value: string) {
  return value.replaceAll("_", " ");
}

function age(seconds: number) {
  if (seconds < 60) return Math.max(1, seconds) + " sec";
  if (seconds < 3600) return Math.floor(seconds / 60) + " min";
  if (seconds < 86400) return Math.floor(seconds / 3600) + " hr";
  return Math.floor(seconds / 86400) + " d";
}

function Panel({ title, icon, children }: { title: string; icon: ReactNode; children: ReactNode }) {
  return <section className="panel side-panel sources-panel" aria-label={title}>
    <div className="section-heading"><span className="section-icon capture-icon">{icon}</span><h2>{title}</h2></div>
    {children}
  </section>;
}

export function Sources() {
  const [state, setState] = useState<BridgeState | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [sourceName, setSource] = useState("");
  const [taskKind, setTaskKind] = useState("fetch");
  const [expected, setExpected] = useState("");
  const [instruction, setInstruction] = useState("");
  const [importType, setImportType] = useState("note");
  const [pasted, setPasted] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);

  const load = useCallback(async () => setState(await request<BridgeState>("/muse/sources")), []);
  useEffect(() => {
    void load().catch((failure) => setError(failure.message));
  }, [load]);

  async function act(label: string, action: () => Promise<void>) {
    setBusy(label);
    setError("");
    setNotice("");
    try {
      await action();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Jarvis could not complete this request.");
    } finally {
      setBusy("");
    }
  }

  const taskSources = state?.sources.filter((source) => source.tasks && source.status === "active") ?? [];
  const chosen = taskSources.find((source) => source.name === sourceName) ?? taskSources[0];
  const expectedType = chosen?.writes.includes(expected) ? expected : chosen?.writes[0] ?? "";

  function draft(event: FormEvent) {
    event.preventDefault();
    if (!chosen || !instruction.trim()) return;
    void act("draft", async () => {
      await request("/muse/tasks", {
        source: chosen.name, kind: taskKind, expected_type: expectedType, instructions: instruction,
      });
      setInstruction("");
      await load();
    });
  }

  return <div className="sources-page">
    <div className="sources-heading">
      <p role="status">{state?.health ?? "Loading imported records…"}</p>
      <button type="button" className="button secondary" disabled={!!busy}
        onClick={() => void act("refresh", load)}><RefreshCw size={15} /> Refresh</button>
    </div>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="saved" role="status"><Check size={15} />{notice}</p>}
    <div className="sources-grid">
      <Panel title="Connections" icon={<Database size={18} />}>
        {!state?.sources.length && <p className="source-empty">Enroll a Muse source on your Mac to start syncing.</p>}
        {state?.sources.map((source) => <article key={source.name} className="source-entry">
          <div className="source-row">
            <div><strong>{source.name}</strong>{source.name !== source.kind &&
              <span className="source-detail">{name(source.kind)}</span>}</div>
            <span className={"source-status " + source.status}>{name(source.status)}</span>
          </div>
          {source.types.map((row) => <div className="source-count" key={row.type}>
            <div><strong>{name(row.type)}</strong><span className="source-detail">
              Synced {formatTime.format(row.last_sync * 1000)} · {row.count} {row.count === 1 ? "record" : "records"}
            </span></div>
            <span className={"source-status " + (row.stale ? "stale" : row.aging ? "aging" : "fresh")}>
              {row.stale ? row.stale + " stale" : row.aging ? row.aging + " aging" : "Fresh"}
            </span>
          </div>)}
          {source.status === "paused" && <button className="button secondary" disabled={!!busy}
            onClick={() => void act(source.name, async () => {
              await request("/muse/sources/" + encodeURIComponent(source.name) + "/resume", {});
              await load();
            })}>Resume after review</button>}
        </article>)}
      </Panel>
      <Panel title="Needs attention" icon={<AlertCircle size={18} />}>
        {!state?.quarantine.length && <p className="source-empty">No quarantined records.</p>}
        {state?.quarantine.map((item) => <article key={item.id} className="source-entry">
          <strong>{item.source}{item.type && " · " + name(item.type)}</strong>
          <p>{item.message}</p><span className="source-detail">{formatTime.format(item.at * 1000)}</span>
        </article>)}
      </Panel>
      <Panel title="Wants" icon={<Clock3 size={18} />}>
        {!state?.wants.length && <p className="source-empty">No pending sync requests.</p>}
        {state?.wants.length ? <a className="button secondary" href="/v1/dashboard/muse/wants" download="MUSE_WANTS.md">
          <ArrowDownToLine size={15} /> Export wants
        </a> : null}
        {state?.wants.map((want) => <article key={want.source + want.id} className="source-entry">
          <div className="source-row"><strong>{name(want.type)}</strong>
            <span className={"source-status " + want.status}>{name(want.status)}</span></div>
          <span className="source-detail">{want.source} · Maximum age {age(want.max_age_seconds)} · Priority {want.priority}</span>
          {Object.entries(want.filters).map(([key, value]) => <span className="source-detail" key={key}>
            {name(key)} {Array.isArray(value) ? value.join(", ") : String(value)}
          </span>)}
        </article>)}
      </Panel>
      <Panel title="Muse tasks" icon={<ListChecks size={18} />}>
        {chosen ? <form className="source-form" onSubmit={draft}>
          <label>Source<select value={chosen.name} onChange={(event) => { setSource(event.target.value); setExpected(""); }}>
            {taskSources.map((source) => <option key={source.name}>{source.name}</option>)}
          </select></label>
          <div className="source-form-row">
            <label>Task<select value={taskKind} onChange={(event) => setTaskKind(event.target.value)}>
              <option value="fetch">Fetch</option><option value="export">Export</option><option value="screenshot">Screenshot</option>
            </select></label>
            <label>Result type<select value={expectedType} onChange={(event) => setExpected(event.target.value)}>
              {chosen.writes.map((type) => <option key={type} value={type}>{name(type)}</option>)}
            </select></label>
          </div>
          <label>Exact instructions<textarea rows={3} value={instruction} maxLength={4000}
            placeholder="What should Muse fetch or export?" onChange={(event) => setInstruction(event.target.value)} /></label>
          <button className="button primary" disabled={!!busy || !instruction.trim()}>Review task</button>
        </form> : <p className="source-empty">Enroll a source with task scope to request a reviewed action.</p>}
        {state?.tasks.map((task) => <article key={task.id} className={"source-entry" + (task.status === "pending" ? " task-review" : "")}>
          <div className="source-row"><strong>{name(task.kind)} · {task.source}</strong>
            <span className={"source-status " + task.status}>{task.status === "pending" ? "Approval required" : name(task.status)}</span></div>
          <p>{task.instructions}</p>
          <span className="source-detail">Returns {name(task.expected_type)} · Due {formatTime.format(task.deadline * 1000)}</span>
          {task.status === "pending" && <div className="flex gap-2 mt-3" role="group" aria-label="Muse task approval">
            {[false, true].map((approved) => <button key={String(approved)} disabled={!!busy}
              className={"button " + (approved ? "primary" : "secondary")}
              onClick={() => void act(task.id, async () => {
                await request("/muse/tasks/" + task.id + "/decision", { approved });
                await load();
              })}>{approved ? "Approve task" : "Decline task"}</button>)}
          </div>}
        </article>)}
      </Panel>
      <div className="sources-import"><Panel title="Paste import" icon={<FileInput size={18} />}>
        <form className="source-form" onSubmit={(event) => {
          event.preventDefault();
          void act("preview", async () => {
            const data = await request<{ record: Preview }>("/muse/preview", { type: importType, text: pasted });
            setPreview(data.record);
          });
        }}>
          <label>Record type<select value={importType} onChange={(event) => {
            setImportType(event.target.value); setPreview(null);
          }}>
            {state?.types.map((type) => <option key={type.name} value={type.name}>{name(type.name)}</option>)}
          </select></label>
          <label>Pasted data<textarea rows={4} maxLength={24000} value={pasted}
            placeholder="Paste a JSON record or plain text to preview."
            onChange={(event) => { setPasted(event.target.value); setPreview(null); }} /></label>
          <button className="button secondary" disabled={!!busy || !pasted.trim()}>Preview import</button>
        </form>
        {preview && <div className="source-entry" aria-label="Import preview">
          <strong>Preview · {name(preview.type)}</strong>
          <pre className="source-preview">{JSON.stringify(preview.payload, null, 2)}</pre>
          <button className="button primary" disabled={!!busy} onClick={() => void act("import", async () => {
            const result = await request<{ status: string }>("/muse/import", preview);
            if (!["accepted", "duplicate"].includes(result.status)) throw new Error("Review the import in Needs attention.");
            setPreview(null);
            setPasted("");
            setNotice("Record saved.");
            await load();
          })}>Save record</button>
        </div>}
      </Panel></div>
    </div>
  </div>;
}
