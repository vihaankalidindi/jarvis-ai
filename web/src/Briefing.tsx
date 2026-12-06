import {
  ArrowDownRight, ArrowRight, BookOpen, CalendarDays, Check, CircleAlert,
  Clock3, ExternalLink, ListChecks, Newspaper, RefreshCw, Target,
} from "lucide-react";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import { type Briefing as Data, type RankedAction, type RecordSource, age, clock, day, failureText, instant, localAge, plan, usePlan } from "./planning";

export function Section({ title, icon, children, className = "" }: {
  title: string; icon?: ReactNode; children: ReactNode; className?: string;
}) {
  const id = useId();
  return <section className={`panel plan-section ${className}`} aria-labelledby={id}>
    <h2 id={id} className="plan-heading">{icon && <span className="plan-icon" aria-hidden="true">{icon}</span>}{title}</h2>
    {children}
  </section>;
}

export function ReadState({ error, retry }: { error: string; retry: () => void }) {
  return error ? <div className="plan-loading panel">
    <p className="error" role="alert">{error}</p>
    <button className="button secondary" type="button" onClick={retry}>Try again</button>
  </div> : <p className="plan-loading panel" role="status">Loading…</p>;
}

export function SourceLine({ source }: { source: RecordSource }) {
  let link: string | null = null;
  if (source.url) {
    try {
      const url = new URL(source.url);
      if (["http:", "https:"].includes(url.protocol) && !url.username && !url.password) link = url.href;
    } catch { /* Malformed source URLs have no link. */ }
  }
  return <small className="plan-source">
    <span title={`Observed ${instant(source.observed_at)} · synced ${instant(source.fetched_at)}`}>
      {source.app ? `${source.app} · ${source.name}` : source.name} · {age(source.age_seconds)}
    </span>
    {source.freshness === "aging" && <span className="plan-aging">Aging</span>}
    {source.freshness === "stale" && <span className="plan-warning">Stale</span>}
    {source.conflict && <span className="plan-warning">Conflict</span>}
    {link && <a href={link} target="_blank" rel="noopener noreferrer">Source <ExternalLink size={11} /></a>}
  </small>;
}

export function PlanForm({ children, save, submit, reset = false, success = "Saved" }: {
  children: ReactNode; save: (values: FormData) => Promise<void>; submit: string; reset?: boolean; success?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const values = new FormData(form);
    setError("");
    setSaved(false);
    setBusy(true);
    try {
      await save(values);
      if (reset) form.reset();
      setSaved(true);
    } catch (failure) {
      setError(failureText(failure));
    } finally {
      setBusy(false);
    }
  }

  return <form className="plan-form" onSubmit={(event) => void onSubmit(event)} onChange={() => setSaved(false)}>
    <fieldset disabled={busy}>{children}</fieldset>
    <div className="plan-controls">
      <button className="button primary" type="submit" disabled={busy}>{busy ? "Saving…" : submit}</button>
      {saved && <span role="status" className="saved"><Check size={15} /> {success}</span>}
    </div>
    {error && <p className="error" role="alert">{error}</p>}
  </form>;
}

function RankedRow({ action, order, complete, busy }: {
  action: RankedAction; order: number; complete: (id: number) => void; busy: boolean;
}) {
  return <li className="ranked-row">
    <span className="rank" aria-hidden="true">{order}</span>
    <div>
      <strong>{action.title}</strong>
      <p>{action.reason}</p>
      <SourceLine source={action.source} />
    </div>
    {action.id !== null && <button type="button" className="icon-button ranked-done"
      aria-label={`Complete ${action.title}`} title="Complete action" disabled={busy}
      onClick={() => { if (action.id !== null) complete(action.id); }}><Check size={19} /></button>}
  </li>;
}

export function Briefing({ openGoals, openIntelligence }: {
  openGoals: (tab?: "actions" | "decisions") => void;
  openIntelligence?: () => void;
}) {
  const { data, error, refresh } = usePlan<Data>("/today");
  const [actionError, setActionError] = useState("");
  const [active, setActive] = useState<number | null>(null);
  const [finished, setFinished] = useState<number | null>(null);
  if (!data) return <ReadState error={error} retry={refresh} />;
  const today = data;

  async function complete(id: number) {
    setActive(id);
    setActionError("");
    try {
      await plan(`/actions/${id}/status`, { status: "done" });
      setFinished(id);
      refresh();
    } catch (failure) {
      setActionError(failureText(failure));
    } finally {
      setActive(null);
    }
  }

  return <div className="briefing-page plan-page">
    <header className="briefing-banner">
      <div>
        <p className="briefing-caption"><CalendarDays size={16} /> Daily briefing</p>
        <h2>{day(today.day, true)}</h2>
        <p className="briefing-time">Updated {clock(today.generated_at, today.timezone)} · {today.timezone}
          {today.daily_time && ` · Daily alert ${today.daily_time}`}</p>
      </div>
      <button className="button" type="button" onClick={refresh}><RefreshCw size={15} /> Refresh</button>
    </header>
    <p className="plan-health"><CircleAlert size={17} /> {today.health}</p>
    {error && <p className="error" role="alert">{error}</p>}
    <div className="briefing-grid">
      <div className="plan-stack">
        <Section title="Top 3" icon={<Target size={18} />} className="focus-section">
          {actionError && <p className="error" role="alert">{actionError}</p>}
          {today.top.length ? <ol className="ranked-list">
            {today.top.map((action, index) => <RankedRow action={action} order={index + 1}
              key={action.id ?? action.title + action.source.name} complete={(id) => void complete(id)}
              busy={active !== null || finished === action.id} />)}
          </ol> : <p className="plan-empty">Add an action to your plan to start a priority list.</p>}
          <button className="button secondary" type="button" onClick={() => openGoals("actions")}>
            View actions <ArrowRight size={15} />
          </button>
        </Section>
        <Section title="Learning task" icon={<BookOpen size={18} />}>
          {today.learning ? <div className="plan-detail">
            <strong>{today.learning.title}</strong>
            <p>{today.learning.reason}</p>
            <SourceLine source={today.learning.source} />
          </div> : <p className="plan-empty">Mark an action as a learning task to include it here.</p>}
        </Section>
        {!!today.decisions_due.length && <Section title="Decisions to revisit" icon={<ArrowDownRight size={18} />}>
          <ul className="plan-list">
            {today.decisions_due.map((item) => <li key={item.id}><strong>{item.title}</strong><p>Revisit {day(item.revisit_on)}</p>
              <small className="plan-source">Jarvis · {localAge(item.created)}</small></li>)}
          </ul>
          <button className="button secondary" type="button" onClick={() => openGoals("decisions")}>Open decision journal</button>
        </Section>}
        <Section title="News digest" icon={<Newspaper size={18} />}>
          {today.news.length ? <ul className="plan-list">
            {today.news.map((item) => <li key={item.title + item.published_at}>
              <strong>{item.title}</strong>
              <p>{item.summary}</p>
              <p className="plan-meta">{instant(item.published_at, today.timezone)}</p>
              <SourceLine source={item.source} />
            </li>)}
          </ul> : <p className="plan-empty">No news from the last three days is available.</p>}
          {openIntelligence && <button className="button secondary lab-mini" type="button" onClick={openIntelligence}>Open Intelligence</button>}
        </Section>
      </div>
      <div className="plan-stack">
        <Section title="Calendar" icon={<CalendarDays size={18} />}>
          {today.calendar.length ? <ol className="agenda-list">
            {today.calendar.map((item) => <li key={item.start + item.title}>
              <span className="agenda-time"><Clock3 size={13} /> {clock(item.start, today.timezone)} – {clock(item.end, today.timezone)}</span>
              <strong>{item.title}</strong>
              {item.location && <p>{item.location}</p>}
              <SourceLine source={item.source} />
            </li>)}
          </ol> : <p className="plan-empty">No imported events for today.</p>}
        </Section>
        <Section title="Deadlines" icon={<ListChecks size={18} />}>
          {today.deadlines.length ? <ul className="plan-list">
            {today.deadlines.map((item, index) => <li key={item.title + item.due_on + index}>
              <div className="plan-row">
                <strong>{item.title}</strong>
                <span className={item.due_on < today.day && item.source.freshness !== "stale" && !item.source.conflict
                  ? "plan-warning" : "plan-meta"}>
                  {item.at ? instant(item.at, today.timezone) : day(item.due_on)}
                </span>
              </div>
              <SourceLine source={item.source} />
            </li>)}
          </ul> : <p className="plan-empty">No open deadlines in the next seven days.</p>}
        </Section>
      </div>
    </div>
  </div>;
}
