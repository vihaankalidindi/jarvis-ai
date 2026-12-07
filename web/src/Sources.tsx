import { AlertCircle, ArrowDownToLine, Check, Clock3, Database, FileInput, ListChecks, RefreshCw, ShieldCheck } from "lucide-react";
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
  reads: string[];
  financial_reads: boolean;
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
  can_manage: boolean;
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
  const [newName, setNewName] = useState("muse");
  const [editName, setEditName] = useState("");
  const [newKind, setNewKind] = useState<"muse" | "manual">("muse");
  const [writes, setWrites] = useState<string[]>([]);
  const [reads, setReads] = useState<string[]>([]);
  const [tasks, setTasks] = useState(false);
  const [financialReads, setFinancialReads] = useState(false);
  const [issued, setIssued] = useState<{ name: string } | null>(null);
  const [endpoint, setEndpoint] = useState(window.location.origin);

  const load = useCallback(async () => setState(await request<BridgeState>("/muse/sources")), []);
  useEffect(() => {
    void load().catch((failure) => setError(failure.message));
    void request<{ settings: { tailnet_enabled: boolean; tailnet_host: string } }>("/control/settings")
      .then((control) => { if (control.settings.tailnet_enabled) setEndpoint(`https://${control.settings.tailnet_host}`); })
      .catch(() => undefined);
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

  function toggle(type: string, list: string[], change: (value: string[]) => void) {
    change(list.includes(type) ? list.filter((item) => item !== type) : [...list, type]);
  }

  async function copyConnection() {
    if (!issued) return;
    if (!window.confirm(`Copy ${issued.name}'s private credential and Muse instructions to this Mac's clipboard?`)) return;
    await request("/muse/sources/" + encodeURIComponent(issued.name) + "/copy", {
      base_url: endpoint.trim(), approved: true,
    });
    setNotice("Connection instructions copied. Paste them into Muse's private settings.");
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
      {state?.can_manage && <Panel title="Connect a source" icon={<ShieldCheck size={18} />}>
        <p className="source-detail">Choose exactly what Muse may send or read. Jarvis keeps its credential in this Mac's Keychain and shows it only when you create or rotate it.</p>
        <form className="source-form" onSubmit={(event) => {
          event.preventDefault();
          if (!window.confirm(`${editName ? "Change" : "Create"} ${newName} with ${writes.length} write and ${reads.length} read scopes? ${editName ? "Its old credential will stop working." : ""}`)) return;
          void act("enroll", async () => {
            const route = editName ? "/muse/sources/" + encodeURIComponent(editName) + "/permissions" : "/muse/sources/enroll";
            const created = await request<{ name: string }>(route, {
              name: newName, kind: newKind, writes, reads, tasks, financial_reads: financialReads, approved: true,
            });
            setIssued(created);
            setNotice(editName ? "Permissions updated. Copy the new instructions into Muse." : "Connection created. Copy the instructions before closing this page.");
            setEditName("");
            await load();
          });
        }}>
          <div className="source-form-row">
            <label>Connection name<input value={newName} maxLength={40} pattern="[a-z0-9-]+" required disabled={!!editName}
              onChange={(event) => setNewName(event.target.value)} /></label>
            <label>Connection type<select value={newKind} disabled={!!editName} onChange={(event) => {
              setNewKind(event.target.value as "muse" | "manual"); setTasks(false);
            }}><option value="muse">Muse</option><option value="manual">Manual client</option></select></label>
          </div>
          <div className="source-scopes">
            <strong>Data permissions</strong>
            <div className="source-scope-head"><span>Type</span><span>Send to Jarvis</span><span>Read from Jarvis</span></div>
            {state?.types.map((type) => <div className="source-scope-row" key={type.name}>
              <span>{name(type.name)} <small>{type.domain}</small></span>
              <input type="checkbox" aria-label={`Allow ${type.name} writes`} checked={writes.includes(type.name)}
                onChange={() => toggle(type.name, writes, setWrites)} />
              <input type="checkbox" aria-label={`Allow ${type.name} reads`} checked={reads.includes(type.name)}
                onChange={() => toggle(type.name, reads, setReads)} />
            </div>)}
          </div>
          {newKind === "muse" && <label className="check-field"><input type="checkbox" checked={tasks}
            onChange={(event) => setTasks(event.target.checked)} /> Allow Muse to claim tasks I approve in Jarvis</label>}
          {reads.some((type) => ["transaction", "account_balance", "holding", "price_quote"].includes(type)) &&
            <label className="check-field"><input type="checkbox" checked={financialReads}
              onChange={(event) => setFinancialReads(event.target.checked)} /> Explicitly allow these financial reads</label>}
          <div className="source-actions"><button className="button primary" disabled={!!busy || !newName.trim() || (!writes.length && !reads.length)}>{editName ? "Save permissions and rotate token" : "Create connection"}</button>
            {editName && <button type="button" className="button secondary" onClick={() => { setEditName(""); setNewName("muse"); setWrites([]); setReads([]); setTasks(false); setFinancialReads(false); }}>Cancel edit</button>}</div>
        </form>
        {issued && <div className="source-entry source-secret" role="status">
          <strong>Save this connection now · {issued.name}</strong>
          <p>Its credential stays in Mac Keychain. The Copy button puts the scoped connection details on this Mac's clipboard for Muse. Rotating disables the old token immediately.</p>
          <label className="source-form">Muse server address<input value={endpoint}
            onChange={(event) => setEndpoint(event.target.value)} /></label>
          <div className="source-actions">
            <button className="button primary" type="button" onClick={() => void act("copy", copyConnection)}>Copy token and Muse instructions</button>
            <button className="button secondary" type="button" onClick={() => setIssued(null)}>Done</button>
          </div>
        </div>}
      </Panel>}
      <Panel title="Connections" icon={<Database size={18} />}>
        {!state?.sources.length && <p className="source-empty">Create a scoped connection above to start syncing.</p>}
        {state?.sources.map((source) => <article key={source.name} className="source-entry">
          <div className="source-row">
            <div><strong>{source.name}</strong>{source.name !== source.kind &&
              <span className="source-detail">{name(source.kind)}</span>}</div>
            <span className={"source-status " + source.status}>{name(source.status)}</span>
          </div>
          <p className="source-detail">Can send: {source.writes.join(", ") || "none"}<br />Can read: {source.reads.join(", ") || "none"}{source.tasks && " · Approved tasks"}{source.financial_reads && " · Financial reads"}</p>
          {source.types.map((row) => <div className="source-count" key={row.type}>
            <div><strong>{name(row.type)}</strong><span className="source-detail">
              Synced {formatTime.format(row.last_sync * 1000)} · {row.count} {row.count === 1 ? "record" : "records"}
            </span></div>
            <span className={"source-status " + (row.stale ? "stale" : row.aging ? "aging" : "fresh")}>
              {row.stale ? row.stale + " stale" : row.aging ? row.aging + " aging" : "Fresh"}
            </span>
          </div>)}
          {state?.can_manage && source.status === "paused" && <button className="button secondary" disabled={!!busy}
            onClick={() => void act(source.name, async () => {
              if (!window.confirm(`Resume ${source.name} after reviewing its rejected records?`)) return;
              await request("/muse/sources/" + encodeURIComponent(source.name) + "/resume", { approved: true });
              await load();
            })}>Resume after review</button>}
          {state?.can_manage && !["inbox", "manual", "direct", "statements"].includes(source.name) && <div className="source-actions">
            <button className="button secondary" disabled={!!busy} onClick={() => {
              setEditName(source.name); setNewName(source.name); setNewKind(source.kind as "muse" | "manual");
              setWrites([...source.writes]); setReads([...source.reads]); setTasks(source.tasks);
              setFinancialReads(source.financial_reads); window.scrollTo({ top: 0, behavior: "smooth" });
            }}>Edit permissions</button>
            {source.status === "active" && <button className="button secondary" disabled={!!busy}
              onClick={() => { if (window.confirm(`Pause ${source.name} and stop its sync?`)) void act(source.name, async () => {
                await request("/muse/sources/" + encodeURIComponent(source.name) + "/pause", { approved: true }); await load();
              }); }}>Pause</button>}
            {source.status !== "revoked" && <button className="button secondary" disabled={!!busy}
              onClick={() => { if (window.confirm(`Rotate ${source.name}'s credential? Muse must use the new token.`)) void act(source.name, async () => {
                setIssued(await request<{ name: string }>("/muse/sources/" + encodeURIComponent(source.name) + "/rotate", { approved: true }));
                setNotice("Credential rotated. Copy the new instructions now."); await load();
              }); }}>Rotate token</button>}
            {source.status !== "revoked" && <button className="button secondary" disabled={!!busy}
              onClick={() => { if (window.confirm(`Revoke ${source.name} immediately? Muse will lose access.`)) void act(source.name, async () => {
                await request("/muse/sources/" + encodeURIComponent(source.name) + "/revoke", { approved: true }); await load();
              }); }}>Revoke</button>}
            <button className="button secondary" disabled={!!busy} onClick={() => {
              const typed = window.prompt(`Delete ${source.name} and its imported records? Type its name to confirm.`);
              if (typed !== source.name) return;
              void act(source.name, async () => {
                await request("/muse/sources/" + encodeURIComponent(source.name) + "/forget", { approved: true, name: typed });
                await load();
              });
            }}>Forget records</button>
          </div>}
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
