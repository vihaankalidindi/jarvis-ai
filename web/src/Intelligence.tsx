import { BookOpen, ChartNoAxesCombined, ListFilter, Newspaper, Radar, Search } from "lucide-react";
import { useState } from "react";
import { PlanForm, ReadState, Section, SourceLine } from "./Briefing";
import { DraftForm } from "./LabForm";
import { type Dossier, type Focus, type IntelligenceReport, type LabRecord, type Watch, evidenceKinds, lab, useLab } from "./labData";
import { day, instant, text } from "./planning";

const watchKinds: Record<Watch["kind"], string> = { company: "Company", role: "Role", topic: "Topic", industry: "Industry" };
const focuses: Record<Focus, string> = { company: "Company", market: "Market", technology: "Technology" };

function WatchForm({ record, refresh }: { record?: LabRecord<Watch>; refresh: () => void }) {
  const value = record?.value;
  return <DraftForm path="/intelligence/watches" record={record} submit={record ? "Save watch changes" : "Add watch"} saved={refresh}
    fields={(data) => ({ term: text(data, "term"), kind: text(data, "kind"), active: data.has("active") })}>
    <label>Watch term<input name="term" maxLength={240} required defaultValue={value?.term} /></label>
    <div className="form-row">
      <label>Watch type<select name="kind" defaultValue={value?.kind ?? "topic"}>
        {Object.entries(watchKinds).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select></label>
      <label className="check-field"><input type="checkbox" name="active" defaultChecked={value?.active ?? true} /> Active</label>
    </div>
  </DraftForm>;
}

function WatchDigest({ data, refresh }: { data: IntelligenceReport; refresh: () => void }) {
  return <div className="goal-layout lab-layout">
    <div className="plan-stack">
      <Section title="News digest" icon={<Newspaper size={18} />}>
        {data.digest.length ? <ul className="plan-list">{data.digest.map((item) => <li key={item.source.url ?? item.title}>
          <strong>{item.title}</strong><p>{item.summary}</p>
          <p className="plan-meta">Published {instant(item.published_at, data.timezone)}</p>
          <SourceLine source={item.source} />
        </li>)}</ul> : <p className="plan-empty">The digest shows articles published in the last three days as your sources sync.</p>}
      </Section>
      <Section title="Weekly watch trends" icon={<ChartNoAxesCombined size={18} />}>
        <p className="plan-meta">{day(data.week_start)}–{day(data.through)} compared with the week of {day(data.previous_start)}. Counts use imported news and observed job listings.</p>
        {data.trends.length ? <ul className="plan-list">{data.trends.map((trend) => <li key={trend.watch.id}>
          <div className="plan-row"><strong>{trend.watch.value.term}</strong><span className="lab-tag">{watchKinds[trend.watch.value.kind]}</span></div>
          <div className="lab-trend">
            <p><strong>{trend.current_count}</strong> this week to date</p><p><strong>{trend.previous_count}</strong> last week</p>
          </div>
          {trend.signals.length ? <details className="plan-expand"><summary>View dated sources</summary>
            <ul className="plan-list">{trend.signals.map((signal) => <li key={signal.kind + signal.source.url + signal.title}>
              <strong>{signal.title}</strong><p className="plan-meta">{day(signal.on)} · {signal.kind === "role" ? "Listing observed" : "Article published"}</p>
              <SourceLine source={signal.source} />
            </li>)}</ul>
          </details> : <p className="plan-meta">Awaiting matching snapshots.</p>}
        </li>)}</ul> : <p className="plan-empty">Add a watch to see relevant changes in your sources.</p>}
      </Section>
    </div>
    <div className="plan-stack">
      <Section title="Watchlist" icon={<Radar size={18} />}>
        {data.watchlist.length ? <ul className="plan-list">{data.watchlist.map((item) => <li key={item.id}>
          <div className="plan-row"><strong>{item.value.term}</strong><span className="lab-tag">{item.value.active ? watchKinds[item.value.kind] : "Paused"}</span></div>
          <SourceLine source={item.source} />
          <details className="plan-expand"><summary>Edit watch</summary>
            <WatchForm key={item.revision} record={item} refresh={refresh} />
          </details>
        </li>)}</ul> : <p className="plan-empty">Track a company, role, topic, or industry.</p>}
      </Section>
      <Section title="New watch" icon={<ListFilter size={18} />}><WatchForm refresh={refresh} /></Section>
    </div>
  </div>;
}

function DatedEvidence({ result }: { result: Dossier }) {
  return <Section title={result.subject} icon={<BookOpen size={18} />}>
    <p className="plan-meta">{focuses[result.focus]} · {result.evidence.length} cited items</p>
    {result.analysis_status === "unavailable" && <p className="plan-warning">Local synthesis was unavailable. The source notes are below.</p>}
    {result.analysis.length > 0 && <div className="lab-analysis">
      <h3>Local model interpretation</h3>
      <ul>{result.analysis.map((item, index) => <li key={index}>
        {item.text} {Array.from(new Set(item.references)).map((number) => <a className="lab-citation"
          href={"#research-citation-" + number} key={number} aria-label={"Evidence " + number}>[{number}]</a>)}
      </li>)}</ul>
    </div>}
    {!result.evidence.length && <p className="plan-empty">No matching sources yet. Add a cited note or prepare a request for Muse.</p>}
    {Object.entries(evidenceKinds).map(([kind, title]) => {
      const evidence = result.evidence.filter((item) => item.kind === kind);
      if (!evidence.length) return null;
      return <div className="lab-findings" key={kind}><h3>{title}</h3>
        <ul className="plan-list">{evidence.map((item) => <li key={item.number} id={"research-citation-" + item.number}>
          <strong>[{item.number}] {item.title}</strong><p>{item.statement}</p>
          <p className="plan-meta">{item.kind === "report" ? "Source date" : "Published"} {day(item.published_on)}</p>
          <SourceLine source={item.source} />
        </li>)}</ul>
      </div>;
    })}
    <div className="lab-findings"><h3>Questions to check</h3><ul className="lab-checks">{result.questions.map((item) => <li key={item}>{item}</li>)}</ul></div>
  </Section>;
}

function ResearchPanel({ openSources, today }: { openSources: () => void; today: string }) {
  const [result, setResult] = useState<Dossier | null>(null);
  const [pending, setPending] = useState(false);
  const { data: sources, error: sourceError, refresh } = useLab<string[]>("/intelligence/research-sources");
  return <div className="goal-layout lab-layout">
    <div className="plan-stack">
      <Section title="Research a subject" icon={<Search size={18} />}>
        <PlanForm submit="Build cited brief" success="Brief ready" save={async (values) => {
          setResult(await lab<Dossier>("/intelligence/research", {
            subject: text(values, "subject"), focus: text(values, "focus"), synthesize: values.has("synthesize"),
          }));
          setPending(false);
        }}>
          <div className="form-row">
            <label>Research subject<input name="subject" required maxLength={240} /></label>
            <label>Research focus<select name="focus">
              {Object.entries(focuses).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select></label>
          </div>
          <label className="check-field"><input name="synthesize" type="checkbox" /> Add a local Ollama synthesis</label>
        </PlanForm>
      </Section>
      {result && <DatedEvidence result={result} />}
    </div>
    <div className="plan-stack">
      <Section title="Add a cited note" icon={<BookOpen size={18} />}>
        <PlanForm submit="Save cited note" reset save={async (values) => {
          await lab("/intelligence/evidence", {
            subject: text(values, "subject"), claims: [{
              kind: text(values, "kind"), title: text(values, "title"), url: text(values, "url"),
              published_on: text(values, "published_on"), text: text(values, "statement"),
            }],
          });
        }}>
          <div className="form-row">
            <label>Note subject<input name="subject" required maxLength={240} /></label>
            <label>Claim type<select name="kind">
              <option value="fact">Reported fact</option><option value="estimate">Estimate</option><option value="opinion">Opinion</option>
            </select></label>
          </div>
          <label>Source title<input name="title" required maxLength={240} /></label>
          <label>Source URL<input name="url" type="url" required maxLength={240} /></label>
          <label>Published date<input name="published_on" type="date" required max={today} /></label>
          <label>Claim as reported<textarea name="statement" rows={3} required maxLength={4000} /></label>
        </PlanForm>
      </Section>
      {result && <Section title="More evidence from Muse" icon={<Radar size={18} />}>
        {sourceError ? <ReadState error={sourceError} retry={refresh} />
          : sources?.length ? <PlanForm submit="Prepare Muse request" success="Request ready for review" save={async (values) => {
            await lab("/intelligence/research-task", { subject: result.subject, focus: result.focus, source: text(values, "source") });
            setPending(true);
          }}>
            <label>Research source<select name="source">{sources.map((source) => <option key={source}>{source}</option>)}</select></label>
          </PlanForm> : <p className="plan-empty">Enroll a Muse source with task access and the <code>research_note</code> write scope.</p>}
        {pending && <button type="button" className="button secondary lab-mini" onClick={openSources}>Review request in Sources</button>}
      </Section>}
    </div>
  </div>;
}

export function Intelligence({ openSources }: { openSources: () => void }) {
  const { data, error, refresh } = useLab<IntelligenceReport>("/intelligence");
  const [mode, setMode] = useState<"watch" | "research">("watch");
  if (!data) return <ReadState error={error} retry={refresh} />;
  return <>
    {error && <p className="error" role="alert">{error}</p>}
    <nav className="plan-tabs" aria-label="Intelligence tools">
      <button type="button" aria-pressed={mode === "watch"} onClick={() => setMode("watch")}>Brief & watchlists</button>
      <button type="button" aria-pressed={mode === "research"} onClick={() => setMode("research")}>Research</button>
    </nav>
    {mode === "watch" ? <WatchDigest data={data} refresh={refresh} /> : <ResearchPanel openSources={openSources} today={data.through} />}
  </>;
}
