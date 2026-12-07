import { BriefcaseBusiness, CalendarClock, FilePenLine, ListChecks, MessagesSquare, Route, Volume2 } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { PlanForm, ReadState, Section, SourceLine } from "./Briefing";
import { CaptureVoice } from "./CaptureVoice";
import {
  type CareerBoard, type DraftVersion, type Feedback, type Keywords, type MaterialKind,
  type Question, type RoadmapStep, type Role, type RoleDraft, type RoleEvidence, type Stage,
  available, dateInput, deadlineKinds, develop, labKinds, materialKinds, optional, stages, useDevelopment, utcDate,
} from "./developmentData";
import { day, failureText, instant, localAge, text } from "./planning";

export function ActionButton({ label, action, disabled = false }: {
  label: string; action: () => Promise<unknown>; disabled?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function activate() {
    setBusy(true);
    setError("");
    try { await action(); }
    catch (failure) { setError(failureText(failure)); }
    finally { setBusy(false); }
  }
  return <div className="development-action">
    <button type="button" className="button secondary" onClick={() => void activate()} disabled={disabled || busy}>
      {busy ? "Working…" : label}
    </button>
    {error && <p role="alert" className="error">{error}</p>}
  </div>;
}

function RoleFields({ value }: { value?: Role }) {
  return <>
    <div className="form-row">
      <label>Company or organization<input name="organization" maxLength={240} defaultValue={value?.organization} required /></label>
      <label>Role title<input name="title" maxLength={240} defaultValue={value?.title} required /></label>
    </div>
    <div className="form-row">
      <label>Application stage<select name="stage" defaultValue={value?.stage ?? "researching"}>
        {Object.entries(stages).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select></label>
      <label>Applied on<input name="applied_on" type="date" defaultValue={value?.applied_on ?? ""} /></label>
    </div>
    <div className="form-row">
      <label>Location<input name="location" maxLength={240} defaultValue={value?.location ?? ""} /></label>
      <label>Contact<input name="contact" maxLength={240} defaultValue={value?.contact ?? ""} /></label>
    </div>
    <label>Posting URL<input name="url" type="url" maxLength={240} defaultValue={value?.url ?? ""} /></label>
    <label>Application deadline<input name="due_at" type="datetime-local" defaultValue={dateInput(value?.due_at)} /></label>
    <label>Job description<textarea name="description" rows={4} maxLength={12000} defaultValue={value?.description} /></label>
    <label>Application notes<textarea name="notes" rows={2} maxLength={4000} defaultValue={value?.notes ?? ""} /></label>
  </>;
}

function roleDraft(values: FormData): RoleDraft {
  return {
    organization: text(values, "organization"), title: text(values, "title"), stage: text(values, "stage") as Stage,
    contact: optional(values, "contact"), location: optional(values, "location"), url: optional(values, "url"),
    notes: optional(values, "notes"), description: text(values, "description"), applied_on: optional(values, "applied_on"),
    due_at: utcDate(values, "due_at"),
  };
}

function Evidence({ role, changed }: { role: Role; changed: () => void }) {
  const result = useDevelopment<RoleEvidence>(`/roles/${role.id}/evidence`, role.revision);
  async function apply(kind: "application_status" | "email_summary", id: string) {
    await develop("/roles/evidence", { kind, id, role_id: role.id, revision: role.revision });
    changed();
  }
  if (!result.data) return <ReadState error={result.error} retry={result.refresh} />;
  const { history, updates, mail } = result.data;
  const reviewed = new Set(history.map((entry) => entry.reference));
  return <>
    <ul className="plan-list">
      {updates.map((item) => {
        const stage = item.payload.status === "interested" ? "researching" : item.payload.status;
        return <li key={item.id}>
          <strong>Reported stage · {stages[stage]}</strong>
          <p className="plan-meta">{instant(item.payload.updated_at)}</p>
          <SourceLine source={item.source} />
          <ActionButton label={reviewed.has(item.id) ? "Update reviewed" : `Set stage to ${stages[stage]}`}
            disabled={!available(item.source) || role.stage === stage || reviewed.has(item.id)}
            action={() => apply("application_status", item.id)} />
        </li>;
      })}
      {mail.map((item) => <li key={item.id}>
        <strong>{item.payload.subject}</strong>
        <p>{item.payload.summary}</p>
        <p className="plan-meta">{item.payload.sender_label} · {instant(item.payload.received_at)}</p>
        <SourceLine source={item.source} />
        {item.suggested_stage && <ActionButton label={reviewed.has(item.id) ? "Update reviewed" : `Use email stage · ${stages[item.suggested_stage]}`}
          disabled={!available(item.source) || item.suggested_stage === role.stage || reviewed.has(item.id)}
          action={() => apply("email_summary", item.id)} />}
      </li>)}
    </ul>
    {!updates.length && !mail.length && <p className="plan-empty">Matching Muse status updates and email summaries will appear here.</p>}
    <details className="plan-expand">
      <summary>Stage history</summary>
      <ul className="plan-list">{history.map((entry, index) => <li key={entry.at + "-" + index}>
        <strong>{stages[entry.stage]}</strong>
        <p className="plan-meta">{entry.source} · {instant(new Date(entry.at * 1000).toISOString())} · {localAge(entry.at)}</p>
      </li>)}</ul>
    </details>
  </>;
}

function RoleDetails({ role, refresh }: { role: Role; refresh: () => void }) {
  return <div className="plan-stack">
    <Section title={role.title} icon={<BriefcaseBusiness size={18} />}>
      <p className="plan-meta development-subtitle">{role.organization} · {stages[role.stage]}</p>
      <PlanForm key={role.revision} submit="Save application" save={async (values) => {
        await develop(`/roles/${role.id}`, { role: roleDraft(values), revision: role.revision });
        refresh();
      }}><RoleFields value={role} /></PlanForm>
    </Section>
    <Section title="Follow-up reminder" icon={<CalendarClock size={18} />}>
      {role.follow_up_at && <p className="plan-meta development-subtitle">Scheduled {instant(new Date(role.follow_up_at * 1000).toISOString())}</p>}
      <PlanForm submit="Set private reminder" save={async (values) => {
        await develop(`/roles/${role.id}/follow-up`, { at: utcDate(values, "at") });
        refresh();
      }}>
        <label>Remind me at<input name="at" type="datetime-local" required defaultValue={dateInput(role.follow_up_at)} /></label>
      </PlanForm>
    </Section>
    <Section title="Application updates" icon={<ListChecks size={18} />}><Evidence role={role} changed={refresh} /></Section>
  </div>;
}

function Pipeline({ board, refresh, selected, choose }: {
  board: CareerBoard; refresh: () => void; selected: number | null; choose: (value: number | null) => void;
}) {
  const [filter, setFilter] = useState<Stage | "all">("all");
  const role = board.roles.find((item) => item.id === selected);
  const filtered = board.roles.filter((item) => filter === "all" || item.stage === filter);
  return <>
    <div className="development-stats" aria-label="Application totals">
      {(["researching", "applied", "interviewing", "offer"] as const).map((status) => <button type="button"
        className="panel" key={status} aria-pressed={filter === status} onClick={() => setFilter(filter === status ? "all" : status)}>
        <span>{stages[status]}</span><strong>{board.roles.filter((item) => item.stage === status).length}</strong>
      </button>)}
    </div>
    <div className="goal-layout development-layout">
      <div className="plan-stack">
        <Section title="Applications" icon={<BriefcaseBusiness size={18} />}>
          <div className="plan-controls">
            <button className="button secondary" type="button" onClick={() => choose(null)}>New application</button>
            {filter !== "all" && <button className="button secondary" type="button" onClick={() => setFilter("all")}>Clear filter</button>}
          </div>
          {filtered.length ? <ul className="plan-list">
            {filtered.map((item) => <li key={item.id}>
              <button className="development-choice" type="button" aria-pressed={selected === item.id} onClick={() => choose(item.id)}>
                <strong>{item.title}</strong><span>{stages[item.stage]}</span>
              </button>
              <p>{item.organization}{item.location && ` · ${item.location}`}</p>
              {item.due_at && <p className="plan-meta">Due {instant(item.due_at)}</p>}
              <small className="plan-source">Jarvis · {localAge(item.updated)}</small>
            </li>)}
          </ul> : <p className="plan-empty development-subtitle">{filter === "all" ? "Track a role to get started." : "No applications in this stage."}</p>}
        </Section>
        {!!board.postings.length && <Section title="Imported postings" icon={<FilePenLine size={18} />}>
          <ul className="plan-list">{board.postings.map((item) => {
            const tracked = board.roles.find((role) => role.url === item.payload.url && role.title === item.payload.title);
            return <li key={item.id}>
              <strong>{item.payload.title}</strong><p>{item.payload.organization}</p>
              {item.payload.due_at && <p className="plan-meta">Due {instant(item.payload.due_at)}</p>}
              <SourceLine source={item.source} />
              {tracked ? <button className="button secondary" type="button" onClick={() => choose(tracked.id)}>Open application</button>
                : <ActionButton label="Track role" disabled={!available(item.source)} action={async () => {
                  const value = await develop<{ id: number }>("/roles/import", { id: item.id });
                  choose(value.id);
                  refresh();
                }} />}
            </li>;
          })}</ul>
        </Section>}
      </div>
      {role ? <RoleDetails key={role.id} role={role} refresh={refresh} /> : <Section title="Track an application" icon={<ListChecks size={18} />}>
        <PlanForm submit="Add application" save={async (values) => {
          const item = await develop<{ id: number }>("/roles", roleDraft(values));
          choose(item.id);
          refresh();
        }}><RoleFields /></PlanForm>
      </Section>}
    </div>
  </>;
}

export function DraftVersions({ versions }: { versions: DraftVersion[] }) {
  return versions.length ? <ul className="plan-list">
    {versions.map((item) => <li key={item.id}><details className="development-version">
      <summary><strong>{({ ...materialKinds, ...labKinds })[item.kind]} · Version {item.version}</strong></summary>
      <small className="plan-source">Jarvis · {localAge(item.saved_at)}</small>
      {item.keywords && <KeywordReport keywords={item.keywords} />}
      <pre className="development-draft">{item.text}</pre>
    </details></li>)}
  </ul> : <p className="plan-empty">Saved versions will appear here.</p>;
}

function KeywordReport({ keywords }: { keywords: Keywords }) {
  const total = keywords.matched.length + keywords.missing.length;
  return <div className="keyword-report">
    <strong>{keywords.matched.length} / {total} posting terms matched</strong>
    {!!keywords.matched.length && <p><b>Matched</b> {keywords.matched.join(", ")}</p>}
    {!!keywords.missing.length && <p><b>Missing</b> {keywords.missing.join(", ")}</p>}
  </div>;
}

function MaterialsForRole({ role }: { role: Role }) {
  const path = `/roles/${role.id}/materials`;
  const versions = useDevelopment<DraftVersion[]>(path);
  const [preview, setPreview] = useState<{ kind: MaterialKind; text: string; keywords: Keywords } | null>(null);
  return <div className="goal-layout development-layout">
    <Section title="Tailor application materials" icon={<FilePenLine size={18} />}>
      <p className="plan-meta development-subtitle">{role.title} · {role.organization}</p>
      {role.description ? <PlanForm submit="Generate local draft" success="Draft ready" save={async (values) => {
        const kind = text(values, "kind") as MaterialKind;
        const result = await develop<{ text: string; keywords: Keywords }>(path + "/preview", { kind, evidence: text(values, "evidence") });
        setPreview({ kind, ...result });
      }}>
        <label>Document type<select name="kind"><option value="resume">Resume</option><option value="cover_letter">Cover letter</option></select></label>
        <label>Your experience<textarea name="evidence" rows={6} maxLength={6500} required placeholder="Paste relevant experience or your current resume" /></label>
      </PlanForm> : <p className="plan-empty">Add a job description in the application details to tailor a draft.</p>}
      {preview && <div className="plan-editor development-subtitle">
        <KeywordReport keywords={preview.keywords} />
        <PlanForm submit="Save draft version" save={async (values) => {
          await develop(path + "/save", { kind: preview.kind, text: text(values, "draft") });
          versions.refresh();
        }}><label>Editable draft<textarea name="draft" rows={10} maxLength={16000} required value={preview.text}
          onChange={(event) => setPreview({ ...preview, text: event.target.value })} /></label></PlanForm>
      </div>}
    </Section>
    <Section title="Saved versions" icon={<ListChecks size={18} />}>
      {versions.data ? <DraftVersions versions={versions.data} /> : <ReadState error={versions.error} retry={versions.refresh} />}
    </Section>
  </div>;
}

function Deadlines({ board, refresh }: { board: CareerBoard; refresh: () => void }) {
  return <div className="goal-layout development-layout">
    <Section title="Career deadlines" icon={<CalendarClock size={18} />}>
      {board.deadlines.length ? <ul className="plan-list">{board.deadlines.map((item) => <li key={item.id}>
        <div className="plan-row"><strong>{item.title}</strong><span className="plan-meta">{deadlineKinds[item.category]}</span></div>
        <p>{item.organization} · {instant(item.due_at)}</p>
        <SourceLine source={item.source} />
        {item.verification_state === "confirmed" && item.verified_at
          ? <p className="plan-meta">Owner verified · {localAge(item.verified_at)}</p>
          : available(item.source) ? <details className="plan-expand">
            <summary>Verify deadline</summary>
            <PlanForm submit="Record verification" save={async () => {
              await develop("/deadlines/verify", { id: item.id, fingerprint: item.fingerprint });
              refresh();
            }}>
              <label className="check-field"><input type="checkbox" required /> I checked the official source and it lists this deadline.</label>
            </PlanForm>
          </details> : <p className="plan-meta">Refresh the source to verify this deadline.</p>}
      </li>)}</ul> : <p className="plan-empty">Add a deadline with its official source.</p>}
    </Section>
    <Section title="New deadline" icon={<CalendarClock size={18} />}>
      <PlanForm submit="Add deadline" reset save={async (values) => {
        await develop("/deadlines", {
          category: text(values, "category"), title: text(values, "title"), organization: text(values, "organization"),
          due_at: utcDate(values, "due_at"), url: text(values, "url"),
        });
        refresh();
      }}>
        <label>Deadline type<select name="category">{Object.entries(deadlineKinds).map(([key, label]) =>
          <option key={key} value={key}>{label}</option>)}</select></label>
        <label>Deadline name<input name="title" required maxLength={240} /></label>
        <label>Organization<input name="organization" required maxLength={240} /></label>
        <label>Due at<input name="due_at" type="datetime-local" required /></label>
        <label>Official source URL<input name="url" type="url" required maxLength={240} /></label>
      </PlanForm>
    </Section>
  </div>;
}

function Practice({ question, voice }: { question: Question; voice: boolean }) {
  const [answer, setAnswer] = useState("");
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const audio = useRef<HTMLAudioElement | null>(null);
  const [audioError, setAudioError] = useState("");
  useEffect(() => () => { audio.current?.pause(); }, []);
  async function play() {
    setAudioError("");
    audio.current ??= new Audio(`/v1/dashboard/development/interview/${question.id}/audio`);
    try { await audio.current.play(); }
    catch { setAudioError("Could not play the question. Check local Piper on your server."); }
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !answer.trim()) return;
    setBusy(true);
    setError("");
    try { setFeedback(await develop<Feedback>("/interview/feedback", { question_id: question.id, text: answer })); }
    catch (failure) { setError(failureText(failure)); }
    finally { setBusy(false); }
  }
  return <>
    <p className="interview-question">{question.prompt}</p>
    {voice && <button className="button secondary development-subtitle" type="button" onClick={() => void play()}>
      <Volume2 size={16} /> Play question
    </button>}
    {audioError && <p className="error" role="alert">{audioError}</p>}
    <form className="plan-form" onSubmit={(event) => void submit(event)}>
      <label>Practice answer<textarea rows={5} value={answer} maxLength={16000} required
        onChange={(event) => { setAnswer(event.target.value); setFeedback(null); }} /></label>
      {voice && <CaptureVoice label="Record answer" disabled={busy} update={(text) => {
        setAnswer((previous) => [previous, text].filter(Boolean).join(" ").slice(0, 16000));
        setFeedback(null);
      }} />}
      <button className="button primary" type="submit" disabled={busy || !answer.trim()}>{busy ? "Reviewing…" : "Get feedback"}</button>
    </form>
    {error && <p className="error" role="alert">{error}</p>}
    {feedback && <div className="plan-editor development-subtitle" aria-label="Interview feedback">
      <h3>Rubric feedback</h3>
      {!!feedback.covered.length && <div><strong>Covered ideas</strong><ul>{feedback.covered.map((item) => <li key={item}>{item}</li>)}</ul></div>}
      {!!feedback.improve.length && <div><strong>Worth addressing</strong><ul>{feedback.improve.map((item) => <li key={item}>{item}</li>)}</ul></div>}
    </div>}
  </>;
}

function Interviews({ voice }: { voice: boolean }) {
  const { data, error, refresh } = useDevelopment<Question[]>("/interview");
  const [category, setCategory] = useState<Question["category"]>("technical");
  const [position, setPosition] = useState(0);
  if (!data) return <ReadState error={error} retry={refresh} />;
  const items = data.filter((item) => item.category === category);
  const current = items[position % items.length];
  return <Section title="Mock interview" icon={<MessagesSquare size={18} />}>
    <div className="plan-filter development-filter">
      <label>Question bank<select value={category} onChange={(event) => {
        setCategory(event.target.value as Question["category"]); setPosition(0);
      }}><option value="technical">Technical</option><option value="behavioral">Behavioral</option></select></label>
      <button className="button secondary" type="button" onClick={() => setPosition(position + 1)}>Next question</button>
    </div>
    {current && <Practice key={current.id} question={current} voice={voice} />}
  </Section>;
}

function Roadmap() {
  const { data, error, refresh } = useDevelopment<RoadmapStep[]>("/roadmap");
  if (!data) return <ReadState error={error} retry={refresh} />;
  return <Section title="Career roadmap" icon={<Route size={18} />}>
    <ol className="plan-list roadmap-list">{data.map((step) => <li key={step.stage}>
      <h3>{step.stage}</h3>
      <p className="plan-meta">{step.roles}</p>
      <p>{step.direction}</p><p>{step.evidence}</p>
      <ul className="roadmap-sources">{step.sources.map((source) => <li key={source.url}>
        <a href={source.url} target="_blank" rel="noopener noreferrer">{source.title}</a> · Checked {day(source.checked_on, true)}
      </li>)}</ul>
    </li>)}</ol>
  </Section>;
}

type Tab = "pipeline" | "materials" | "interviews" | "deadlines" | "roadmap";
export function CareerPanel({ voice }: { voice: boolean }) {
  const { data, error, refresh } = useDevelopment<CareerBoard>("/career");
  const [tab, setTab] = useState<Tab>("pipeline");
  const [selected, choose] = useState<number | null>(null);
  const role = data?.roles.find((item) => item.id === selected) ?? data?.roles[0];
  const needsBoard = tab === "pipeline" || tab === "materials" || tab === "deadlines";
  return <div className="plan-stack">
    <nav className="plan-tabs" aria-label="Career tools">
      {(["pipeline", "materials", "interviews", "deadlines", "roadmap"] as const).map((value) => (
        <button key={value} type="button" aria-pressed={value === tab} onClick={() => setTab(value)}>{value}</button>
      ))}
    </nav>
    {needsBoard && (data ? <>
      {error && <p role="alert" className="error">{error}</p>}
      {tab === "pipeline" && <Pipeline board={data} refresh={refresh} selected={selected} choose={choose} />}
      {tab === "deadlines" && <Deadlines board={data} refresh={refresh} />}
      {tab === "materials" && (role ? <>
        <div className="panel plan-section plan-filter">
          <label>Application<select value={role.id} onChange={(event) => choose(Number(event.target.value))}>
            {data.roles.map((item) => <option key={item.id} value={item.id}>{item.title} · {item.organization}</option>)}
          </select></label>
        </div>
        <MaterialsForRole key={role.id} role={role} />
      </> : <p className="panel plan-loading">Track an application to tailor its materials.</p>)}
    </> : <ReadState error={error} retry={refresh} />)}
    {tab === "interviews" && <Interviews voice={voice} />}
    {tab === "roadmap" && <Roadmap />}
  </div>;
}
