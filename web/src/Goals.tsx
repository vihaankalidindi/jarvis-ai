import { BookOpen, CircleCheck, Flag, ListChecks, NotebookPen, Target } from "lucide-react";
import { useState } from "react";
import { PlanForm, ReadState, Section } from "./Briefing";
import {
  type Action, type ActionDraft, type Cadence, type Decision, type Goal, type Objective,
  type Overview, type Review, day, failureText, localAge, numberId, plan, text, usePlan,
} from "./planning";

export type GoalsTab = "objectives" | "actions" | "reviews" | "decisions";
const horizons = { year: "Yearly", quarter: "Quarterly", week: "Weekly" };
const cadences = { week: "Weekly", month: "Monthly", quarter: "Quarterly" };

export function ObjectiveFields({ goals, today, title = "" }: { goals: Goal[]; today: string; title?: string }) {
  const [area, setArea] = useState<Objective["area"]>("life");
  const [horizon, setHorizon] = useState<Objective["horizon"]>("week");
  const parents = goals.filter((goal) => goal.area === area
    && ((horizon === "week" && goal.horizon === "quarter") || (horizon === "quarter" && goal.horizon === "year")));
  return <>
    <label>Objective name<input name="title" required maxLength={240} defaultValue={title} /></label>
    <div className="form-row">
      <label>Area<select name="area" value={area} onChange={(event) => setArea(event.target.value as Objective["area"])}>
        <option value="life">Life</option><option value="career">Career</option><option value="wealth">Wealth</option>
      </select></label>
      <label>Horizon<select name="horizon" value={horizon} onChange={(event) => setHorizon(event.target.value as Objective["horizon"])}>
        <option value="year">Yearly</option><option value="quarter">Quarterly</option><option value="week">Weekly</option>
      </select></label>
    </div>
    <div className="form-row">
      <label>Date in period<input name="period_start" type="date" defaultValue={today} required /></label>
      <label>Parent objective<select name="parent_id" key={area + horizon} defaultValue="">
        <option value="">None</option>
        {parents.map((goal) => <option key={goal.id} value={goal.id}>{goal.title} · {day(goal.period_start)}</option>)}
      </select></label>
    </div>
    <label>Key result to measure<input name="metric" required maxLength={240} placeholder="e.g. Practice sessions completed" /></label>
    <div className="form-row">
      <label>Starting value<input name="baseline" type="number" step="any" defaultValue="0" required /></label>
      <label>Target value<input name="target" type="number" step="any" required /></label>
    </div>
  </>;
}

export function objective(values: FormData): Objective {
  return {
    title: text(values, "title"), area: text(values, "area") as Objective["area"],
    horizon: text(values, "horizon") as Objective["horizon"], period_start: text(values, "period_start"),
    metric: text(values, "metric"), baseline: Number(text(values, "baseline")),
    target: Number(text(values, "target")), parent_id: numberId(values, "parent_id"),
  };
}

export function ActionFields({ goals, title = "", details = "", due = "" }: {
  goals: Goal[]; title?: string; details?: string; due?: string;
}) {
  return <>
    <label>Action name<input name="title" required maxLength={240} defaultValue={title} /></label>
    <label>Details<textarea name="details" rows={2} maxLength={4000} defaultValue={details} /></label>
    <div className="form-row">
      <label>Due date<input name="due_on" type="date" defaultValue={due} /></label>
      <label>Related goal<select name="goal_id" defaultValue="">
        <option value="">None</option>
        {goals.map((goal) => <option key={goal.id} value={goal.id}>{goal.title}</option>)}
      </select></label>
    </div>
    <div className="form-row">
      <label>Impact<select name="impact" defaultValue="3">
        <option value="1">1 · Low</option><option value="2">2</option><option value="3">3 · Medium</option>
        <option value="4">4</option><option value="5">5 · High</option>
      </select></label>
      <label>Effort in minutes<input name="minutes" type="number" min="5" max="480" defaultValue="30" required /></label>
    </div>
    <label className="check-field"><input type="checkbox" name="learning" /> Learning task</label>
  </>;
}

export function actionDraft(values: FormData): ActionDraft {
  return {
    title: text(values, "title"), details: text(values, "details") || null, due_on: text(values, "due_on") || null,
    goal_id: numberId(values, "goal_id"), impact: Number(text(values, "impact")),
    minutes: Number(text(values, "minutes")), learning: values.has("learning"),
  };
}

function GoalCard({ goal, goals, refresh }: { goal: Goal; goals: Goal[]; refresh: () => void }) {
  const parent = goals.find((item) => item.id === goal.parent_id);
  const progress = Math.min(100, Math.max(0, 100 * (goal.current - goal.baseline) / (goal.target - goal.baseline)));
  return <li className="goal-card">
    <div className="plan-row">
      <strong>{goal.title}</strong>
      <span className="plan-meta">{horizons[goal.horizon]} · {day(goal.period_start)}</span>
    </div>
    <p className="plan-meta goal-area">{goal.area}{parent && ` · Advances ${parent.title}`}</p>
    <div className="plan-row goal-result">
      <span>{goal.metric}</span>
      <strong>{goal.current.toLocaleString()} / {goal.target.toLocaleString()}</strong>
    </div>
    <progress max={100} value={progress} aria-label={`Progress for ${goal.title}`} />
    <small className="plan-source">Jarvis · {localAge(goal.updated)}</small>
    <details className="plan-expand">
      <summary>Update progress</summary>
      <PlanForm submit="Save progress" save={async (values) => {
        await plan(`/goals/${goal.id}/progress`, { current: Number(text(values, "current")) });
        refresh();
      }}>
        <label>Current value<input name="current" type="number" step="any" defaultValue={goal.current} required /></label>
      </PlanForm>
    </details>
  </li>;
}

function Objectives({ data, refresh }: { data: Overview; refresh: () => void }) {
  return <div className="goal-layout">
    <Section title="Objectives" icon={<Target size={18} />}>
      {data.goals.length ? <ul className="plan-list">
        {data.goals.map((goal) => <GoalCard key={goal.id} goal={goal} goals={data.goals} refresh={refresh} />)}
      </ul> : <p className="plan-empty">Add an objective with a measurable key result.</p>}
    </Section>
    <Section title="New objective" icon={<Flag size={18} />}>
      <PlanForm submit="Add objective" reset save={async (values) => {
        await plan("/goals", objective(values));
        refresh();
      }}><ObjectiveFields goals={data.goals} today={data.day} /></PlanForm>
    </Section>
  </div>;
}

function Actions({ data, refresh }: { data: Overview; refresh: () => void }) {
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [showClosed, setShowClosed] = useState(false);
  const items = data.actions.filter((action) => showClosed || action.status === "open");
  async function update(action: Action, status: Action["status"]) {
    setBusy(action.id);
    setError("");
    try {
      await plan(`/actions/${action.id}/status`, { status });
      refresh();
    } catch (failure) {
      setError(failureText(failure));
    } finally {
      setBusy(null);
    }
  }

  return <div className="goal-layout">
    <Section title="Actions" icon={<ListChecks size={18} />}>
      <label className="check-field"><input type="checkbox" checked={showClosed}
        onChange={(event) => setShowClosed(event.target.checked)} /> Show completed and cut actions</label>
      {error && <p className="error" role="alert">{error}</p>}
      {items.length ? <ul className="plan-list">
        {items.map((action) => <li key={action.id}>
          <strong>{action.title}</strong>
          {action.details && <p>{action.details}</p>}
          <p className="plan-meta">
            {action.due_on && `Due ${day(action.due_on)} · `}{action.minutes} min · Impact {action.impact}/5
            {action.learning && " · Learning"}{action.status !== "open" && ` · ${action.status === "done" ? "Completed" : "Cut"}`}
          </p>
          <small className="plan-source">Jarvis · {localAge(action.updated)}</small>
          <div className="plan-controls">
            {action.status === "open" ? <>
              <button className="button secondary" type="button" disabled={busy !== null}
                onClick={() => void update(action, "done")}><CircleCheck size={15} /> Complete</button>
              <button className="button secondary" type="button" disabled={busy !== null}
                onClick={() => void update(action, "cut")}>Cut action</button>
            </> : <button className="button secondary" type="button" disabled={busy !== null}
              onClick={() => void update(action, "open")}>Reopen action</button>}
          </div>
        </li>)}
      </ul> : <p className="plan-empty">No open local actions yet.</p>}
    </Section>
    <Section title="New action" icon={<Flag size={18} />}>
      <PlanForm submit="Add action" reset save={async (values) => {
        await plan("/actions", actionDraft(values));
        refresh();
      }}><ActionFields goals={data.goals} /></PlanForm>
    </Section>
  </div>;
}

function ReviewActions({ title, actions, empty }: { title: string; actions: Action[]; empty: string }) {
  return <div className="review-block">
    <h3>{title}</h3>
    {actions.length ? <ul>{actions.map((item) => <li key={item.id}>
      {item.title} <small className="plan-source">Jarvis · {localAge(item.updated)}</small>
    </li>)}</ul> : <p className="plan-empty">{empty}</p>}
  </div>;
}

function Reviews({ today }: { today: string }) {
  const [cadence, setCadence] = useState<Cadence>("week");
  const [selected, setSelected] = useState(today);
  const path = `/reviews?cadence=${cadence}&day=${selected || today}`;
  const { data, error, refresh } = usePlan<Review>(path);
  return <div className="plan-stack">
    <div className="panel plan-section plan-filter">
      <label>Review period<select value={cadence} onChange={(event) => setCadence(event.target.value as Cadence)}>
        {Object.entries(cadences).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>
      <label>Date in period<input type="date" value={selected} onChange={(event) => setSelected(event.target.value)} /></label>
      {data && <p className="plan-meta">Starts {day(data.start, true)} · Next period {day(data.end)}</p>}
    </div>
    {data ? <div className="goal-layout">
      <Section title={`${cadences[cadence]} review`} icon={<BookOpen size={18} />}>
        {error && <p className="error" role="alert">{error}</p>}
        <div className="review-block">
          <h3>Key results that moved</h3>
          {data.moved.length ? <ul>{data.moved.map(({ goal, before, after, at }) => <li key={goal.id}>
            {goal.title} · {before.toLocaleString()} → {after.toLocaleString()} <small className="plan-source">Jarvis · {localAge(at)}</small>
          </li>)}</ul> : <p className="plan-empty">No metric updates in this period.</p>}
        </div>
        <ReviewActions title="Completed" actions={data.completed} empty="No actions completed in this period." />
        <ReviewActions title="Stalled" actions={data.stalled} empty="No open overdue actions." />
        <ReviewActions title="Consider cutting" actions={data.cut} empty="No overdue low-impact actions." />
        <ReviewActions title="Next period" actions={data.next_actions} empty="No open actions due next period." />
      </Section>
      <Section title="Review notes" icon={<NotebookPen size={18} />}>
        <PlanForm key={path} submit="Save review" save={async (values) => {
          await plan("/reviews", {
            cadence, day: selected || today,
            moved: text(values, "moved"), stalled: text(values, "stalled"), cut: text(values, "cut"), plan: text(values, "plan"),
          });
          refresh();
        }}>
          <label>What moved?<textarea name="moved" rows={2} maxLength={4000} defaultValue={data.notes?.moved} /></label>
          <label>What stalled?<textarea name="stalled" rows={2} maxLength={4000} defaultValue={data.notes?.stalled} /></label>
          <label>What will you cut?<textarea name="cut" rows={2} maxLength={4000} defaultValue={data.notes?.cut} /></label>
          <label>Plan for the next period<textarea name="plan" rows={3} maxLength={4000} defaultValue={data.notes?.plan} /></label>
        </PlanForm>
      </Section>
    </div> : <ReadState error={error} retry={refresh} />}
  </div>;
}

function DecisionCard({ entry, today, refresh }: { entry: Decision; today: string; refresh: () => void }) {
  const due = !entry.reviewed && entry.revisit_on <= today;
  return <li>
    <div className="plan-row"><strong>{entry.title}</strong>
      <span className={due ? "plan-warning" : "plan-meta"}>{entry.reviewed ? "Reviewed" : `Revisit ${day(entry.revisit_on)}`}</span>
    </div>
    <p>{entry.reasoning}</p>
    <p><b>Expected</b> {entry.expected}</p>
    {entry.outcome && <p><b>Outcome</b> {entry.outcome}</p>}
    {entry.lesson && <p><b>Lesson</b> {entry.lesson}</p>}
    <small className="plan-source">Jarvis · {localAge(entry.reviewed ?? entry.created)}</small>
    <details className="plan-expand">
      <summary>{entry.reviewed ? "Edit outcome" : "Record outcome"}</summary>
      <PlanForm submit="Save outcome" save={async (values) => {
        await plan(`/decisions/${entry.id}/review`, { outcome: text(values, "outcome"), lesson: text(values, "lesson") });
        refresh();
      }}>
        <label>Actual outcome<textarea name="outcome" rows={2} required maxLength={4000} defaultValue={entry.outcome ?? ""} /></label>
        <label>Lesson<textarea name="lesson" rows={2} required maxLength={4000} defaultValue={entry.lesson ?? ""} /></label>
      </PlanForm>
    </details>
  </li>;
}

function Decisions({ data, refresh }: { data: Overview; refresh: () => void }) {
  return <div className="goal-layout">
    <Section title="Decision journal" icon={<BookOpen size={18} />}>
      {data.decisions.length ? <ul className="plan-list">
        {data.decisions.map((entry) => <DecisionCard key={entry.id} entry={entry} today={data.day} refresh={refresh} />)}
      </ul> : <p className="plan-empty">Log a decision and pick a date to revisit it.</p>}
    </Section>
    <Section title="New decision" icon={<NotebookPen size={18} />}>
      <PlanForm submit="Log decision" reset save={async (values) => {
        await plan("/decisions", {
          title: text(values, "title"), reasoning: text(values, "reasoning"),
          expected: text(values, "expected"), revisit_on: text(values, "revisit_on"),
        });
        refresh();
      }}>
        <label>Decision<input name="title" maxLength={240} required /></label>
        <label>Reasoning<textarea name="reasoning" rows={3} maxLength={4000} required /></label>
        <label>Expected outcome<textarea name="expected" rows={2} maxLength={4000} required /></label>
        <label>Revisit date<input name="revisit_on" type="date" min={data.day} required /></label>
      </PlanForm>
    </Section>
  </div>;
}

export function GoalsPanel({ tab, select }: { tab: GoalsTab; select: (value: GoalsTab) => void }) {
  const { data, error, refresh } = usePlan<Overview>("/goals");
  return <div className="plan-page">
    <nav className="plan-tabs" aria-label="Goals and reviews">
      {(["objectives", "actions", "reviews", "decisions"] as const).map((value) => (
        <button key={value} type="button" aria-pressed={tab === value} onClick={() => select(value)}>{value}</button>
      ))}
    </nav>
    {data ? <>
      {error && <p className="error" role="alert">{error}</p>}
      {tab === "objectives" && <Objectives data={data} refresh={refresh} />}
      {tab === "actions" && <Actions data={data} refresh={refresh} />}
      {tab === "reviews" && <Reviews today={data.day} />}
      {tab === "decisions" && <Decisions data={data} refresh={refresh} />}
    </> : <ReadState error={error} retry={refresh} />}
  </div>;
}
