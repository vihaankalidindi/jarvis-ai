import { useCallback, useEffect, useState } from "react";
import { request } from "./api";
import { BackupPanel } from "./BackupPanel";

type Settings = {
  messages: boolean; apps: string[]; shortcuts: string[]; home: string[];
  disabled_tools: string[]; fast_model: string; planning_model: string;
  code_model: string; vision_model: string;
  tailnet_enabled: boolean; tailnet_host: string; tailnet_login: string; tailnet_devices: string[];
};
type State = {
  settings: Settings; installed_models: string[]; available_models: string[];
  tools: string[]; knowledge_folder: string; inbox: string;
  tailnet_status: string;
  available_shortcuts: string[];
};

function native(action: string) {
  const handler = (window as Window & { webkit?: { messageHandlers?: { jarvis?: { postMessage: (data: object) => void } } } })
    .webkit?.messageHandlers?.jarvis;
  handler?.postMessage({ action });
  return !!handler;
}

const descriptions: Record<string, string> = {
  calendar_list: "Read calendar", calendar_create: "Create events", calendar_update: "Change events",
  reminder_create: "Create reminders", timer_start: "Start timers", notes_create: "Save notes",
  notes_list: "Read notes", files_list: "List approved files", file_read: "Read approved files",
  message_send: "Send Messages", app_open: "Open approved apps", shortcut_run: "Run approved Shortcuts",
  home_control: "Control Home devices through approved Shortcuts", memory_change: "Edit saved memory",
  imported_records: "Use imported records in answers",
};

export function ControlCenter() {
  const [state, setState] = useState<State | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [folder, setFolder] = useState("");
  const [model, setModel] = useState("qwen3:8b");
  const [appsText, setAppsText] = useState("");
  const [shortcutsText, setShortcutsText] = useState("");
  const [homeText, setHomeText] = useState("");
  const [devicesText, setDevicesText] = useState("");
  const [selectedShortcut, setSelectedShortcut] = useState("");
  const load = useCallback(async () => {
    const value = await request<State>("/control/settings");
    setState(value);
    setSettings(value.settings);
    setFolder(value.knowledge_folder);
    setAppsText(value.settings.apps.join("\n"));
    setShortcutsText(value.settings.shortcuts.join("\n"));
    setHomeText(value.settings.home.join("\n"));
    setDevicesText(value.settings.tailnet_devices.join("\n"));
  }, []);
  useEffect(() => { void load().catch((failure) => setError(failure.message)); }, [load]);
  useEffect(() => {
    const picked = (event: Event) => {
      const detail = (event as CustomEvent<{ purpose: string; path: string }>).detail;
      if (detail.purpose === "knowledge-folder") {
        setFolder(detail.path);
        setNotice("Knowledge folder saved. Restart Jarvis to apply it.");
      }
      if (detail.purpose === "app-bundle") setAppsText((current) =>
        current.split("\n").includes(detail.path) ? current : [current.trim(), detail.path].filter(Boolean).join("\n"));
    };
    window.addEventListener("jarvis-picked", picked);
    return () => window.removeEventListener("jarvis-picked", picked);
  }, []);

  async function act(label: string, operation: () => Promise<void>) {
    setBusy(label); setError(""); setNotice("");
    try { await operation(); } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Jarvis could not complete this change.");
    } finally { setBusy(""); }
  }

  function change<K extends keyof Settings>(key: K, value: Settings[K]) {
    setSettings((previous) => previous ? { ...previous, [key]: value } : previous);
  }

  function lines(value: string) { return [...new Set(value.split(/[\n,]/).map((item) => item.trim()).filter(Boolean))]; }

  if (!state || !settings) return <div className="control-center"><p role="status">Loading Mac controls…</p>{error && <p className="error">{error}</p>}</div>;
  return <div className="control-center">
    <div className="control-heading"><div><span className="eyebrow">LOCAL CONTROL CENTER</span><h2>Connect and authorize Jarvis</h2>
      <p>Choose what Jarvis can reach. External actions still ask you for approval each time.</p></div>
      <button className="button secondary" onClick={() => void act("refresh", load)} disabled={!!busy}>Refresh</button></div>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="saved" role="status">{notice}</p>}
    <div className="control-grid">
      <section className="panel control-card"><h3>Local models</h3><p>Models run on this Mac through Ollama. Downloads are free and stay in its local model store.</p>
        <label>Fast answer model<select value={settings.fast_model} onChange={(event) => change("fast_model", event.target.value)}>
          {state.available_models.filter((name) => name !== "nomic-embed-text").map((name) => <option key={name}>{name}</option>)}</select></label>
        <label>Planning model<select value={settings.planning_model} onChange={(event) => change("planning_model", event.target.value)}>
          {state.available_models.filter((name) => name !== "nomic-embed-text").map((name) => <option key={name}>{name}</option>)}</select></label>
        <label>Coding model<select value={settings.code_model} onChange={(event) => change("code_model", event.target.value)}>
          {state.available_models.filter((name) => name !== "nomic-embed-text").map((name) => <option key={name}>{name}</option>)}</select></label>
        <label>Vision model<select value={settings.vision_model} onChange={(event) => change("vision_model", event.target.value)}>
          {state.available_models.filter((name) => name !== "nomic-embed-text").map((name) => <option key={name}>{name}</option>)}</select></label>
        <p>Installed: {state.installed_models.join(", ") || "Ollama is unavailable"}</p>
        <div className="control-inline"><select aria-label="Model to download" value={model} onChange={(event) => setModel(event.target.value)}>
          {state.available_models.map((name) => <option key={name}>{name}</option>)}</select>
          <button className="button secondary" disabled={!!busy || state.installed_models.includes(model)} onClick={() => {
            if (!window.confirm(`Download the free ${model} model to this Mac?`)) return;
            void act("model", async () => { await request("/control/models/pull", { model, approved: true }); await load(); setNotice(`${model} installed locally.`); });
          }}>{busy === "model" ? "Downloading…" : "Download"}</button></div>
      </section>
      <section className="panel control-card"><h3>Private data and Muse</h3>
        <p>Muse Bridge and the inbox run locally. Create scoped credentials, rotate or revoke them, and copy the full integration instructions from Sources.</p>
        <div className="control-inline"><a className="button primary" href="/?view=sources">Manage Muse connections</a>
          <button className="button secondary" onClick={() => native("open-inbox")}>Open inbox</button></div>
        <p>Inbox: {state.inbox || "Unavailable"}</p>
        <label>Approved knowledge folder<input readOnly value={folder || "No folder approved"} /></label>
        <div className="control-inline"><button className="button secondary" onClick={() => native("knowledge-folder")}>Choose folder…</button>
          {folder && <button className="button secondary" onClick={() => native("remove-knowledge-folder")}>Remove access</button>}
          <button className="button secondary" onClick={() => native("restart")}>Restart to apply</button></div>
      </section>
      <section className="panel control-card"><h3>Mac actions</h3>
        <p>Allow only the actions you want Jarvis to propose. Sending, changing, or controlling still requires a separate approval.</p>
        <label className="check-field"><input type="checkbox" checked={settings.messages} onChange={(event) => change("messages", event.target.checked)} /> Allow Messages</label>
        <label>Approved app bundle IDs<textarea rows={3} value={appsText} placeholder="com.apple.Safari"
          onChange={(event) => setAppsText(event.target.value)} /></label>
        <button className="button secondary" onClick={() => native("app-bundle")}>Choose an app…</button>
        <label>Approved Shortcut names<textarea rows={3} value={shortcutsText}
          onChange={(event) => setShortcutsText(event.target.value)} /></label>
        <label>Approved Home Shortcut names<textarea rows={3} value={homeText}
          onChange={(event) => setHomeText(event.target.value)} /></label>
        {!!state.available_shortcuts.length && <div className="control-inline"><select aria-label="Shortcut" value={selectedShortcut}
          onChange={(event) => setSelectedShortcut(event.target.value)}>
          <option value="">Choose an installed Shortcut</option>
          {state.available_shortcuts.map((name) => <option key={name}>{name}</option>)}</select>
          <button className="button secondary" disabled={!selectedShortcut} onClick={() => setShortcutsText((current) =>
            current.split("\n").includes(selectedShortcut) ? current : [current.trim(), selectedShortcut].filter(Boolean).join("\n"))}>Allow Shortcut</button>
          <button className="button secondary" disabled={!selectedShortcut} onClick={() => setHomeText((current) =>
            current.split("\n").includes(selectedShortcut) ? current : [current.trim(), selectedShortcut].filter(Boolean).join("\n"))}>Allow as Home action</button></div>}
      </section>
      <section className="panel control-card"><h3>Assistant tool permissions</h3>
        <p>Turn off what Jarvis can do through chat. Dashboard pages may still display data you open directly. A pending approval cannot run a disabled tool after restart.</p>
        <div className="control-tool-list">{state.tools.map((tool) => <label className="check-field" key={tool}>
          <input type="checkbox" checked={!settings.disabled_tools.includes(tool)} onChange={(event) =>
            change("disabled_tools", event.target.checked ? settings.disabled_tools.filter((name) => name !== tool) : [...settings.disabled_tools, tool])} />
          {descriptions[tool] || tool.replaceAll("_", " ")}</label>)}</div>
      </section>
      <section className="panel control-card"><h3>iPhone and Tailscale</h3>
        <p>Jarvis can admit only the Tailscale devices you list. Install and sign in to the free Tailscale app first, then enter its host and device IPs here.</p>
        <button className="button secondary" onClick={() => native("open-tailscale")}>Get Tailscale for Mac</button>
        <p role="status">{state.tailnet_status}</p>
        <label className="check-field"><input type="checkbox" checked={settings.tailnet_enabled}
          onChange={(event) => change("tailnet_enabled", event.target.checked)} /> Enable private device access</label>
        <label>Mac Tailscale host<input value={settings.tailnet_host} placeholder="your-mac.your-tailnet.ts.net"
          onChange={(event) => change("tailnet_host", event.target.value)} /></label>
        <label>Tailscale login<input value={settings.tailnet_login} placeholder="you@example.com"
          onChange={(event) => change("tailnet_login", event.target.value)} /></label>
        <label>Allowed device Tailscale IPs<textarea rows={3} value={devicesText}
          onChange={(event) => setDevicesText(event.target.value)} /></label>
      </section>
      <BackupPanel native={native} />
    </div>
    <div className="control-save"><button className="button primary" disabled={!!busy} onClick={() => {
      if (!window.confirm("Save these connection and automation permissions, then restart Jarvis?")) return;
      void act("save", async () => {
        await request("/control/settings", { settings: { ...settings,
          apps: lines(appsText), shortcuts: lines(shortcutsText), home: lines(homeText),
          tailnet_devices: lines(devicesText),
        }, approved: true });
        setNotice("Settings saved. Restarting local services…");
        if (!native("restart")) setNotice("Settings saved. Reopen the Jarvis Mac app to apply them.");
      });
    }}>{busy === "save" ? "Saving…" : "Save and restart Jarvis"}</button></div>
  </div>;
}
