import { BookOpen, CircleDollarSign, ClipboardList, Users } from "lucide-react";
import { useState } from "react";
import { ReadState, Section, SourceLine } from "./Briefing";
import { optional } from "./developmentData";
import { ProjectForm } from "./IncomeProjectForm";
import { DraftForm } from "./LabForm";
import { type Experiment, type IncomeOverview, type LabRecord, type Lead, type LedgerRow, type ProjectDetail, useLab } from "./labData";
import { money } from "./moneyData";
import { day, text } from "./planning";

const root = (id: string) => "/income/projects/" + id;

function ExperimentForm({ id, record, refresh }: {
  id: string; record?: LabRecord<Experiment>; refresh: () => void;
}) {
  const value = record?.value;
  return <DraftForm path={root(id) + "/experiments"} record={record} submit={value ? "Save experiment result" : "Add experiment"}
    fields={(data) => ({
      title: text(data, "title"), hypothesis: text(data, "hypothesis"), cheapest_test: text(data, "cheapest_test"),
      metric: text(data, "metric"), cost_limit: optional(data, "cost_limit"), time_limit_hours: optional(data, "time_limit_hours"),
      due_on: optional(data, "due_on"), result: optional(data, "result"), decision: optional(data, "decision") ?? "pending",
    })} saved={refresh}>
    <label>Experiment name<input name="title" required maxLength={240} defaultValue={value?.title} /></label>
    <label>Hypothesis<textarea name="hypothesis" required maxLength={4000} rows={2} defaultValue={value?.hypothesis} /></label>
    <label>Smallest useful test<textarea name="cheapest_test" required maxLength={4000} rows={2} defaultValue={value?.cheapest_test} /></label>
    <label>Success metric<textarea name="metric" required maxLength={4000} rows={2} defaultValue={value?.metric} /></label>
    <div className="form-row">
      <label>Cost cap<input name="cost_limit" type="number" min="0" step="any" defaultValue={value?.cost_limit ?? ""} /></label>
      <label>Hours cap<input name="time_limit_hours" type="number" min="0" step="any" defaultValue={value?.time_limit_hours ?? ""} /></label>
    </div>
    <label>Check result on<input name="due_on" type="date" defaultValue={value?.due_on ?? ""} /></label>
    {value && <>
      <label>Observed result<textarea name="result" maxLength={4000} rows={2} defaultValue={value.result ?? ""} /></label>
      <label>Decision<select name="decision" defaultValue={value.decision}>
        <option value="pending">Pending</option><option value="kill">Stop</option><option value="pivot">Pivot</option><option value="scale">Scale</option>
      </select></label>
    </>}
  </DraftForm>;
}

function Experiments({ data, refresh }: { data: ProjectDetail; refresh: () => void }) {
  const { id, value } = data.project;
  return <div className="goal-layout lab-layout">
    <Section title="Experiments" icon={<ClipboardList size={18} />}>
      {data.experiments.length ? <ul className="plan-list">{data.experiments.map((item) => <li key={item.id}>
        <div className="plan-row"><strong>{item.value.title}</strong><span className="lab-tag">{item.value.decision}</span></div>
        <dl className="lab-evidence"><dt>Hypothesis</dt><dd>{item.value.hypothesis}</dd>
          <dt>Test</dt><dd>{item.value.cheapest_test}</dd><dt>Success metric</dt><dd>{item.value.metric}</dd>
          {item.value.result && <><dt>Observed result</dt><dd>{item.value.result}</dd></>}
        </dl>
        <p className="plan-meta">
          {[item.value.cost_limit !== null && `Budget ${money(item.value.cost_limit, value.currency)}`,
            item.value.time_limit_hours !== null && `${item.value.time_limit_hours} hr cap`,
            item.value.due_on && `Check ${day(item.value.due_on)}`].filter(Boolean).join(" · ")}
        </p>
        <SourceLine source={item.source} />
        <details className="plan-expand"><summary>Edit experiment and result</summary>
          <ExperimentForm key={item.revision} id={id} record={item} refresh={refresh} />
        </details>
      </li>)}</ul> : <p className="plan-empty">Start by testing the assumption that matters most, with a measurable result.</p>}
    </Section>
    <Section title="New experiment" icon={<ClipboardList size={18} />}>
      <ExperimentForm id={id} refresh={refresh} />
    </Section>
  </div>;
}

function LedgerForm({ data, record, refresh }: {
  data: ProjectDetail; record?: LedgerRow; refresh: () => void;
}) {
  const value = record?.value;
  const currency = data.project.value.currency;
  return <DraftForm path={root(data.project.id) + "/ledger"} record={record?.revision ? { id: record.id, revision: record.revision } : undefined}
    submit={record ? "Save entry changes" : "Record entry"} saved={refresh} fields={(values) => ({
      title: text(values, "title"), kind: text(values, "kind"), amount: text(values, "amount"), day: text(values, "day"), currency,
    })}>
    <label>Entry name<input name="title" required maxLength={240} defaultValue={value?.title} /></label>
    <label>Entry type<select name="kind" defaultValue={value?.kind ?? "income"}>
      <option value="income">Income</option><option value="expense">Expense</option><option value="hours">Hours worked</option>
    </select></label>
    <div className="form-row">
      <label>Amount ({currency} or hours)<input name="amount" required type="number" min="0.000001" step="any" defaultValue={value?.amount} /></label>
      <label>Posting date<input name="day" type="date" required max={data.day} defaultValue={value?.day ?? data.day} /></label>
    </div>
  </DraftForm>;
}

function LedgerPanel({ data, refresh }: { data: ProjectDetail; refresh: () => void }) {
  const { currency, ledger_label, title } = data.project.value;
  return <div className="goal-layout lab-layout">
    <Section title="Project ledger" icon={<CircleDollarSign size={18} />}>
      {data.ledger.length ? <>
        <p className="plan-meta">{data.ledger.length} of {data.revenue.count} records · Latest posting dates first</p>
        <ul className="plan-list">{data.ledger.map((item) => <li key={item.id}>
          <div className="plan-row"><strong>{item.value.title}</strong>
            <span>{item.value.kind === "hours" ? `${item.value.amount} hr` : money(item.value.amount, currency)}</span></div>
          <p className="plan-meta">{item.value.kind} · {day(item.value.day)}</p>
          <SourceLine source={item.source} />
          {item.revision !== null && <details className="plan-expand"><summary>Edit ledger entry</summary>
            <LedgerForm key={item.revision} data={data} record={item} refresh={refresh} />
          </details>}
        </li>)}</ul>
      </> : <p className="plan-empty">Record income, expenses, and time spent on this project.</p>}
    </Section>
    <Section title="New ledger entry" icon={<CircleDollarSign size={18} />}>
      <p className="plan-meta">Muse entries use the label “{ledger_label ?? title}” in {currency}.</p>
      <LedgerForm data={data} refresh={refresh} />
    </Section>
  </div>;
}

function LeadForm({ id, record, refresh }: { id: string; record?: LabRecord<Lead>; refresh: () => void }) {
  const value = record?.value;
  return <DraftForm path={root(id) + "/leads"} record={record} submit={record ? "Save lead changes" : "Add lead"}
    fields={(data) => ({
      name: text(data, "name"), organization: optional(data, "organization"), contact: optional(data, "contact"),
      stage: text(data, "stage"), follow_up: optional(data, "follow_up"), notes: optional(data, "notes"),
    })} saved={refresh}>
    <div className="form-row">
      <label>Name<input name="name" required maxLength={240} defaultValue={value?.name} /></label>
      <label>Organization<input name="organization" maxLength={240} defaultValue={value?.organization ?? ""} /></label>
    </div>
    <label>Contact details<input name="contact" maxLength={240} defaultValue={value?.contact ?? ""} /></label>
    <div className="form-row">
      <label>Status<select name="stage" defaultValue={value?.stage ?? "new"}>
        {["new", "contacted", "qualified", "customer", "closed"].map((stage) => <option key={stage}>{stage}</option>)}
      </select></label>
      <label>Follow-up date<input name="follow_up" type="date" defaultValue={value?.follow_up ?? ""} /></label>
    </div>
    <label>Context<textarea name="notes" maxLength={4000} rows={2} defaultValue={value?.notes ?? ""} /></label>
  </DraftForm>;
}

function Leads({ data, refresh }: { data: ProjectDetail; refresh: () => void }) {
  const project = data.project;
  const [draftLead, setDraftLead] = useState("");
  const chosen = data.leads.find((item) => item.id === draftLead);
  return <div className="goal-layout lab-layout">
    <div className="plan-stack">
      <Section title="Leads and customers" icon={<Users size={18} />}>
        {data.leads.length ? <ul className="plan-list">{data.leads.map((item) => <li key={item.id}>
          <div className="plan-row"><strong>{item.value.name}</strong><span className="lab-tag">{item.value.stage}</span></div>
          <p className="plan-meta">{[item.value.organization, item.value.contact,
            item.value.follow_up && `Follow up ${day(item.value.follow_up)}`].filter(Boolean).join(" · ")}</p>
          {item.value.notes && <p>{item.value.notes}</p>}
          <SourceLine source={item.source} />
          <details className="plan-expand"><summary>Edit lead</summary>
            <LeadForm key={item.revision} id={project.id} record={item} refresh={refresh} />
          </details>
        </li>)}</ul> : <p className="plan-empty">Add the people you have permission to contact about this project.</p>}
      </Section>
      <Section title="Saved outreach drafts" icon={<BookOpen size={18} />}>
        {data.drafts.length ? <ul className="plan-list">{data.drafts.map((item) => <li key={item.id}>
          <details><summary>{item.value.subject}</summary>
            <p className="plan-meta">Draft for {data.leads.find((lead) => lead.id === item.value.lead_id)?.value.name}</p>
            <SourceLine source={item.source} />
            <DraftForm path={root(project.id) + "/outreach"} record={item} key={item.revision} submit="Save draft changes" saved={refresh}
              fields={(values) => ({ lead_id: item.value.lead_id, subject: text(values, "subject"), body: text(values, "body") })}>
              <label>Subject<input name="subject" required maxLength={240} defaultValue={item.value.subject} /></label>
              <label>Message<textarea name="body" required maxLength={4000} rows={5} defaultValue={item.value.body} /></label>
            </DraftForm>
          </details>
        </li>)}</ul> : <p className="plan-empty">Draft outreach here for your own review.</p>}
      </Section>
    </div>
    <div className="plan-stack">
      <Section title="New lead" icon={<Users size={18} />}><LeadForm id={project.id} refresh={refresh} /></Section>
      {data.leads.length > 0 && <Section title="Prepare outreach" icon={<BookOpen size={18} />}>
        <label className="lab-field">Draft for<select value={draftLead} onChange={(event) => setDraftLead(event.target.value)}>
          <option value="">Choose a lead</option>{data.leads.map((item) => <option key={item.id} value={item.id}>{item.value.name}</option>)}
        </select></label>
        {chosen && <DraftForm key={chosen.id} path={root(project.id) + "/outreach"} submit="Save outreach draft"
          saved={() => { setDraftLead(""); refresh(); }} fields={(values) => ({
            lead_id: chosen.id, subject: text(values, "subject"), body: text(values, "body"),
          })}>
          <label>Subject<input name="subject" required maxLength={240} defaultValue="Quick question about your priorities" /></label>
          <label>Message<textarea name="body" required maxLength={4000} rows={5}
            defaultValue={`Hi ${chosen.value.name},\n\nI’m working on ${project.value.title} and would value your perspective. Would you be open to a short conversation about the problem you’re trying to solve?\n\nThanks`} /></label>
        </DraftForm>}
      </Section>}
    </div>
  </div>;
}

export function IncomeProjectPanel({ identifier, rubric }: { identifier: string; rubric: IncomeOverview["rubric"] }) {
  const { data, error, refresh } = useLab<ProjectDetail>(root(identifier));
  const [tab, setTab] = useState("experiments");
  if (!data) return <ReadState error={error} retry={refresh} />;
  const { project, revenue } = data;
  const { currency, title } = project.value;
  const metrics = [
    ["Income", money(revenue.income, currency)],
    ["Expenses", money(revenue.expense, currency)],
    ["Hours worked", revenue.hours + " hr"],
    ["Effective hourly rate", money(revenue.effective_hourly, currency)],
    ["Estimated runway", revenue.runway_months === null ? "—" : revenue.runway_months + " mo"],
  ];
  return <>
    {error && <p className="error" role="alert">{error}</p>}
    <Section title={title} icon={<CircleDollarSign size={18} />}>
      <p>{project.value.summary}</p>
      <div className="lab-metrics">{metrics.map(([label, amount]) => <div key={label}><small>{label}</small><strong>{amount}</strong></div>)}</div>
      <p className="plan-meta">Net {money(revenue.net, currency)} · 30-day net burn {money(revenue.net_burn_30d, currency)} · Score {project.score === null ? "unscored" : `${project.score}/100`}</p>
      {revenue.sources.map((source) => <SourceLine key={source.name} source={source} />)}
      <details className="plan-expand"><summary>Edit project or rubric</summary>
        <ProjectForm record={project} rubric={rubric} key={project.revision} saved={refresh} />
      </details>
    </Section>
    <nav className="plan-tabs" aria-label="Income project">
      {Object.entries({ experiments: "Experiments", ledger: "Ledger", leads: "Leads & outreach" }).map(([key, label]) =>
        <button type="button" key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</button>)}
    </nav>
    {tab === "experiments" ? <Experiments data={data} refresh={refresh} />
      : tab === "ledger" ? <LedgerPanel data={data} refresh={refresh} /> : <Leads data={data} refresh={refresh} />}
  </>;
}
