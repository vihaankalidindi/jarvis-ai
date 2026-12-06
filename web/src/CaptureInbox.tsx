import { Inbox, Mail as MailIcon, RefreshCw, Search as SearchIcon } from "lucide-react";
import { type FormEvent, useState } from "react";
import { PlanForm, ReadState, Section, SourceLine } from "./Briefing";
import { ActionFields, ObjectiveFields, actionDraft, objective } from "./Goals";
import {
  type Category, type InboxEntry, type Mail, type Match, type Overview,
  failureText, instant, plan, text, usePlan,
} from "./planning";

function Filing({ entry, overview, done }: { entry: InboxEntry; overview: Overview; done: () => void }) {
  const [kind, setKind] = useState<Category>(entry.suggested);
  if (entry.source.conflict) return <p className="plan-empty">Resolve the source conflict before filing this item.</p>;
  return <div className="plan-editor">
    <label>File as<select value={kind} onChange={(event) => setKind(event.target.value as Category)}>
      <option value="task">Task</option><option value="goal">Goal</option>
      <option value="note">Note</option><option value="idea">Idea</option>
    </select></label>
    <PlanForm key={kind} submit={`File as ${kind}`} save={async (values) => {
      const fields = kind === "task" ? { action: actionDraft(values) }
        : kind === "goal" ? { goal: objective(values) } : { title: text(values, "title") };
      await plan("/inbox/file", { reference: entry.reference, kind, ...fields });
      done();
    }}>
      {kind === "task" ? <ActionFields goals={overview.goals} title={entry.title} details={entry.text} due={entry.due_on ?? ""} />
        : kind === "goal" ? <ObjectiveFields goals={overview.goals} today={overview.day} title={entry.title} />
        : <label>Title<input name="title" defaultValue={entry.title} required maxLength={240} /></label>}
    </PlanForm>
  </div>;
}

function InboxPanel({ revision }: { revision: number | undefined }) {
  const { data, error, refresh } = usePlan<InboxEntry[]>("/inbox", revision);
  const overview = usePlan<Overview>("/goals");
  const [saved, setSaved] = useState("");
  return <Section title="Capture inbox" icon={<Inbox size={18} />}>
    <div className="plan-controls inbox-tools">
      <button className="button secondary" type="button" onClick={refresh}><RefreshCw size={14} /> Refresh inbox</button>
      {saved && <span className="saved" role="status">{saved}</span>}
    </div>
    {!data || !overview.data ? <ReadState error={error || overview.error} retry={() => { refresh(); overview.refresh(); }} />
      : !data.length ? <p className="plan-empty">New captures and imported items appear here for triage.</p>
      : <ul className="plan-list inbox-list">
        {data.map((entry) => <li key={entry.reference}>
          <details>
            <summary>
              <div className="plan-row"><strong>{entry.title}</strong><span className="plan-meta">Suggested {entry.suggested}</span></div>
              <SourceLine source={{ ...entry.source, url: null }} />
            </summary>
            <p className="inbox-text">{entry.text}</p>
            {!!entry.source.url && <SourceLine source={entry.source} />}
            {overview.data && <Filing entry={entry} overview={overview.data}
              done={() => { setSaved("Item filed."); refresh(); overview.refresh(); }} />}
          </details>
        </li>)}
      </ul>}
    {data && !!error && <p className="error" role="alert">{error}</p>}
  </Section>;
}

function SearchPanel() {
  const [results, setResults] = useState<Match[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const query = text(fields, "query");
    if (!query || busy) return;
    setBusy(true);
    setError("");
    try {
      setResults(await plan<Match[]>("/search", { query, kind: text(fields, "kind") }));
    } catch (failure) {
      setError(failureText(failure));
    } finally {
      setBusy(false);
    }
  }

  return <Section title="Search workspace" icon={<SearchIcon size={18} />}>
    <form className="plan-form" onSubmit={(event) => void submit(event)}>
      <fieldset disabled={busy}>
        <label>Search words<input type="search" name="query" required maxLength={240} placeholder="Search your saved records" /></label>
        <label>Record type<select name="kind" defaultValue="all">
          <option value="all">All records</option><option value="note">Notes</option>
          <option value="document">Documents</option><option value="conversation">Conversations</option>
        </select></label>
      </fieldset>
      <button className="button primary" type="submit" disabled={busy}>{busy ? "Searching…" : "Search workspace"}</button>
    </form>
    {error && <p className="error" role="alert">{error}</p>}
    {results && (results.length ? <ul className="plan-list">
      {results.map((item) => <li key={item.id + item.kind}>
        <div className="plan-row"><strong>{item.title}</strong><span className="plan-meta">{item.kind}</span></div>
        <p>{item.excerpt}</p>
        <SourceLine source={item.source} />
      </li>)}
    </ul> : <p className="plan-empty" role="status">No matching records.</p>)}
  </Section>;
}

function Reply({ entry }: { entry: Mail }) {
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const points = text(values, "points");
    if (!points || busy) return;
    setBusy(true);
    setError("");
    try {
      setDraft((await plan<{ text: string }>("/email/draft", { email_id: entry.id, points })).text);
    } catch (failure) {
      setError(failureText(failure));
    } finally {
      setBusy(false);
    }
  }

  if (entry.source.freshness === "stale" || entry.source.conflict) {
    return <p className="plan-empty">Refresh the source before drafting a reply.</p>;
  }
  return <div className="plan-editor">
    <form className="plan-form" onSubmit={(event) => void generate(event)}>
      <label>Points to include<textarea name="points" rows={2} maxLength={4000} required /></label>
      <button type="submit" className="button secondary" disabled={busy}>{busy ? "Drafting locally…" : "Draft reply"}</button>
    </form>
    {error && <p className="error" role="alert">{error}</p>}
    {draft !== null && <PlanForm submit="Save reviewed draft" save={async (values) => {
      await plan("/email/save", { email_id: entry.id, text: text(values, "reply") });
    }}>
      <label>Reply draft<textarea name="reply" rows={5} maxLength={4000} required value={draft}
        onChange={(event) => setDraft(event.target.value)} /></label>
      <p className="plan-meta">Saves to your local notes.</p>
    </PlanForm>}
  </div>;
}

function EmailPanel({ enabled }: { enabled: boolean }) {
  const { data, error, refresh } = usePlan<Mail[]>("/email");
  return <Section title="Email summaries" icon={<MailIcon size={18} />}>
    <button className="button secondary" type="button" onClick={refresh}><RefreshCw size={14} /> Refresh email</button>
    {!data ? <ReadState error={error} retry={refresh} />
      : data.length ? <ul className="plan-list inbox-list">{data.map((item) => <li key={item.id}>
        <details>
          <summary><strong>{item.subject}</strong>
            <p className="plan-meta">{item.sender_label} · {instant(item.received_at)}</p>
            <SourceLine source={{ ...item.source, url: null }} />
          </summary>
          <p className="inbox-text">{item.summary}</p>
          {!!item.source.url && <SourceLine source={item.source} />}
          <Reply entry={item} />
        </details>
      </li>)}</ul> : <p className="plan-empty">
        {enabled ? "No email summaries imported yet. Enable email_summary for your Muse source." : "Enable the Muse Bridge to import email summaries."}
      </p>}
    {data && !!error && <p className="error" role="alert">{error}</p>}
  </Section>;
}

export function CaptureInboxPanel({ revision, muse }: { revision: number | undefined; muse: boolean }) {
  const [tab, select] = useState<"inbox" | "search" | "email">("inbox");
  return <div className="plan-page">
    <nav className="plan-tabs" aria-label="Capture workspace">
      {(["inbox", "search", "email"] as const).map((tabName) => <button key={tabName} type="button"
        aria-pressed={tabName === tab} onClick={() => select(tabName)}>{tabName}</button>)}
    </nav>
    {tab === "inbox" && <InboxPanel revision={revision} />}
    {tab === "search" && <SearchPanel />}
    {tab === "email" && <EmailPanel enabled={muse} />}
  </div>;
}
