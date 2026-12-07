import { useCallback, useEffect, useState } from "react";
import { request } from "./api";

type BackupState = {
  destinations: string[]; scheduled: boolean; hour: number; recipient: string;
  active_data: string; restores: string[]; ready: boolean;
};

export function BackupPanel({ native }: { native: (action: string) => boolean }) {
  const [state, setState] = useState<BackupState | null>(null);
  const [destinations, setDestinations] = useState<string[]>([]);
  const [scheduled, setScheduled] = useState(false);
  const [hour, setHour] = useState(2);
  const [archive, setArchive] = useState("");
  const [restored, setRestored] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    const value = await request<BackupState>("/control/backup");
    setState(value); setDestinations(value.destinations); setScheduled(value.scheduled); setHour(value.hour);
  }, []);
  useEffect(() => { void load().catch((failure) => setError(failure.message)); }, [load]);
  useEffect(() => {
    const picked = (event: Event) => {
      const detail = (event as CustomEvent<{ purpose: string; path: string }>).detail;
      if (detail.purpose === "backup-folder") setDestinations((current) =>
        current.includes(detail.path) ? current : [...current, detail.path]);
      if (detail.purpose === "restore-file") setArchive(detail.path);
    };
    window.addEventListener("jarvis-picked", picked);
    return () => window.removeEventListener("jarvis-picked", picked);
  }, []);

  async function act(label: string, action: () => Promise<void>) {
    setBusy(label); setError(""); setNotice("");
    try { await action(); } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The encrypted backup could not finish.");
    } finally { setBusy(""); }
  }

  return <section className="panel control-card control-backup">
    <h3>Encrypted backups</h3>
    <p>Jarvis creates an age encryption key on this Mac. Copies in your selected folders contain only encrypted archives. Keep this Mac and its private key safe.</p>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="saved" role="status">{notice}</p>}
    {!state?.ready && <p className="error">The backup tool is unavailable in this package.</p>}
    <strong>Destinations</strong>
    {destinations.map((path) => <div className="control-inline" key={path}><span className="backup-path">{path}</span>
      <button className="button secondary" onClick={() => setDestinations((current) => current.filter((item) => item !== path))}>Remove</button></div>)}
    <button className="button secondary" disabled={destinations.length >= 3} onClick={() => native("backup-folder")}>Choose backup folder…</button>
    <label className="check-field"><input type="checkbox" checked={scheduled} onChange={(event) => setScheduled(event.target.checked)} /> Back up every night</label>
    {scheduled && <label>Hour on this Mac<select value={hour} onChange={(event) => setHour(Number(event.target.value))}>
      {Array.from({ length: 24 }, (_, index) => <option key={index} value={index}>{String(index).padStart(2, "0")}:00</option>)}</select></label>}
    <div className="control-inline"><button className="button primary" disabled={!!busy || !destinations.length || !state?.ready} onClick={() => {
      if (!window.confirm("Save these encrypted backup destinations and schedule?")) return;
      void act("configure", async () => { await request("/control/backup/configure", { destinations, scheduled, hour, approved: true });
        await load(); setNotice("Encrypted backup configured."); });
    }}>Save backup settings</button>
      <button className="button secondary" disabled={!!busy || !state?.recipient} onClick={() => {
        if (!window.confirm("Create an encrypted backup in every selected destination now?")) return;
        void act("run", async () => { const result = await request<{ copies: string[] }>("/control/backup/run", { approved: true });
          setNotice(`Encrypted backup saved: ${result.copies.join(", ")}`); });
      }}>{busy === "run" ? "Backing up…" : "Back up now"}</button></div>
    {state?.recipient && <p>Public backup recipient: <code>{state.recipient}</code></p>}
    <div className="backup-restore"><strong>Restore a copy</strong>
      <p>Jarvis restores into a new folder and keeps the current data. You choose when to switch.</p>
      <div className="control-inline"><button className="button secondary" onClick={() => native("restore-file")}>Choose encrypted archive…</button>
        <span className="backup-path">{archive || "No archive selected"}</span></div>
      <button className="button secondary" disabled={!archive || !!busy} onClick={() => {
        if (!window.confirm(`Restore ${archive} into a new local folder?`)) return;
        void act("restore", async () => { const result = await request<{ data_dir: string }>("/control/backup/restore", { archive, approved: true });
          setRestored(result.data_dir); await load(); setNotice("Restore verified. Choose it below to use it."); });
      }}>{busy === "restore" ? "Restoring…" : "Restore and verify"}</button>
      {state && <label>Data to use on next launch<select value={restored || state.active_data} onChange={(event) => setRestored(event.target.value)}>
        {[state.active_data, ...state.restores.filter((value) => value !== state.active_data)].map((path) =>
          <option key={path} value={path}>{path}</option>)}</select></label>}
      {restored && restored !== state?.active_data && <button className="button primary" disabled={!!busy} onClick={() => {
        if (!window.confirm(`Switch Jarvis to ${restored} after restart? The current data stays untouched.`)) return;
        void act("activate", async () => { await request("/control/backup/activate", { data_dir: restored, approved: true });
          setNotice("Switching to restored data…"); native("restart"); });
      }}>Use selected restore and restart</button>}
    </div>
  </section>;
}
