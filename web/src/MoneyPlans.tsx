import { Bell, BookOpen, PiggyBank, Target } from "lucide-react";
import { useRef, useState } from "react";
import { PlanForm, Section, SourceLine } from "./Briefing";
import { ActionButton } from "./Career";
import { optional, utcDate } from "./developmentData";
import { type Balance, type MoneyReminder, type MoneyWorkspace, type SavingsGoal, finance, money, reminderCategories } from "./moneyData";
import { day, instant, text } from "./planning";

function GoalFields({ accounts, value }: { accounts: Balance[]; value?: SavingsGoal }) {
  const [tracking, setTracking] = useState(value?.account_label ? "account" : "manual");
  const options = Array.from(new Set([...accounts.map((item) => item.account_label), ...(value?.account_label ? [value.account_label] : [])]));
  return <>
    <label>Goal name<input name="title" maxLength={240} required defaultValue={value?.title} /></label>
    <div className="form-row">
      <label>Target amount<input name="target" type="number" min="0.000001" step="any" required defaultValue={value?.target} /></label>
      <label>Target date<input name="due_on" type="date" defaultValue={value?.due_on ?? ""} /></label>
    </div>
    <label>Track progress<select value={tracking} onChange={(event) => setTracking(event.target.value)}>
      <option value="manual">Enter an amount</option>
      <option value="account" disabled={!options.length}>Use a tracked account</option>
    </select></label>
    {tracking === "account" ? <label>Savings account<select name="account_label" required defaultValue={value?.account_label ?? ""}>
      <option value="">Choose an account</option>
      {options.map((label) => <option key={label} value={label}>{label}</option>)}
    </select></label> : <label>Amount saved<input name="saved" type="number" min="0" step="any" required defaultValue={value?.saved ?? "0"} /></label>}
  </>;
}

function goalData(values: FormData, currency: string) {
  return {
    currency, title: text(values, "title"), target: text(values, "target"), saved: optional(values, "saved"),
    account_label: optional(values, "account_label"), due_on: optional(values, "due_on"),
  };
}

function Goals({ workspace, refresh }: { workspace: MoneyWorkspace; refresh: () => void }) {
  const requestId = useRef("");
  const { currency, balances } = workspace.report;
  return <Section title="Savings goals" icon={<Target size={18} />}>
    {workspace.goals.length ? <ul className="plan-list">{workspace.goals.map((item) => <li key={item.id}>
      <div className="plan-row"><strong>{item.title}</strong>
        <span>{money(item.progress, currency)} / {money(item.target, currency)}</span></div>
      {item.progress !== null ? <meter className="money-meter" aria-label={item.title + " progress"}
        min={0} max={Number(item.target)} value={Math.min(Number(item.progress), Number(item.target))} />
        : <p className="plan-meta">Linked balance unavailable</p>}
      {(item.due_on || item.account_label) && <p className="plan-meta">
        {[item.account_label, item.due_on ? `Target ${day(item.due_on)}` : ""].filter(Boolean).join(" · ")}
      </p>}
      <SourceLine source={item.source} />
      <details className="plan-expand">
        <summary>Edit savings goal</summary>
        <PlanForm key={item.revision} submit="Save goal changes" save={async (values) => {
          await finance("/goals", { id: item.id, revision: item.revision, goal: goalData(values, currency) });
          refresh();
        }}><GoalFields accounts={balances.accounts} value={item} /></PlanForm>
      </details>
    </li>)}</ul> : <p className="plan-empty money-intro">Track a saved amount or link a balance to a goal.</p>}
    <details className="plan-expand" open={!workspace.goals.length || undefined}>
      <summary>New savings goal</summary>
      <PlanForm submit="Add savings goal" reset save={async (values) => {
        requestId.current ||= crypto.randomUUID();
        await finance("/goals", { id: requestId.current, goal: goalData(values, currency) });
        requestId.current = "";
        refresh();
      }}>
        <GoalFields accounts={balances.accounts} />
      </PlanForm>
    </details>
  </Section>;
}

function ReminderRow({ item, zone, refresh }: { item: MoneyReminder; zone: string; refresh: () => void }) {
  const [confirm, setConfirm] = useState(false);
  const next = item.cancelled ? undefined : item.dates.find((value) => new Date(value).getTime() > Date.now());
  return <li>
    <div className="plan-row"><strong>{item.title}</strong><span className="plan-meta">{reminderCategories[item.category]}</span></div>
    <p className="plan-meta">{item.cancelled ? "Cancelled" : next ? `Next ${instant(next, zone)} · ${item.frequency}` : "Schedule complete"}</p>
    {item.notes && <p>{item.notes}</p>}
    {next && (confirm ? <div className="plan-controls">
      <ActionButton label="Confirm cancellation" action={async () => {
        await finance(`/reminders/${item.id}/cancel`, { confirmed: true });
        setConfirm(false);
        refresh();
      }} />
      <button type="button" className="button secondary" onClick={() => setConfirm(false)}>Keep reminders</button>
    </div> : <button type="button" className="button secondary money-small-action" onClick={() => setConfirm(true)}>Cancel future alerts</button>)}
  </li>;
}

function Reminders({ workspace, refresh }: { workspace: MoneyWorkspace; refresh: () => void }) {
  const [frequency, setFrequency] = useState("once");
  const requestId = useRef("");
  const zone = workspace.report.timezone;
  return <Section title="Private money reminders" icon={<Bell size={18} />}>
    {!!workspace.reminders.length && <ul className="plan-list">{workspace.reminders.map((item) =>
      <ReminderRow key={item.id} item={item} zone={zone} refresh={refresh} />)}</ul>}
    <PlanForm submit="Schedule private reminder" save={async (values) => {
      requestId.current ||= crypto.randomUUID();
      await finance("/reminders", {
        id: requestId.current, title: text(values, "title"), category: text(values, "category"),
        first_at: utcDate(values, "first_at"), frequency,
        occurrences: frequency === "once" ? 1 : Number(text(values, "occurrences")),
        notes: optional(values, "notes"),
      });
      requestId.current = "";
      refresh();
    }}>
      <label>Reminder name<input name="title" maxLength={240} required /></label>
      <label>Reminder type<select name="category">
        {Object.entries(reminderCategories).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
      </select></label>
      <label>First alert<input name="first_at" type="datetime-local" required /></label>
      <div className="form-row">
        <label>Repeat<select value={frequency} onChange={(event) => setFrequency(event.target.value)}>
          <option value="once">Once</option><option value="monthly">Monthly</option>
          <option value="quarterly">Quarterly</option><option value="yearly">Yearly</option>
        </select></label>
        {frequency !== "once" && <label>Occurrences<input name="occurrences" type="number" min="1" max="24" required defaultValue="6" /></label>}
      </div>
      <label>Private notes<textarea name="notes" maxLength={4000} rows={2} /></label>
      <p className="plan-meta">Repeated alerts follow {zone}. Notification text stays generic.</p>
    </PlanForm>
  </Section>;
}

export function MoneyPlansPanel({ workspace, refresh }: { workspace: MoneyWorkspace; refresh: () => void }) {
  return <div className="goal-layout money-layout">
    <div className="plan-stack">
      <Goals key={workspace.report.currency} workspace={workspace} refresh={refresh} />
      <Section title="Planning references" icon={<BookOpen size={18} />}>
        <ul className="plan-list money-references">
          <li><strong>Tax deadlines</strong><p>Check the filing date that applies to you before setting an alert.</p>
            <a href="https://www.irs.gov/filing/individuals/when-to-file" rel="noopener noreferrer" target="_blank">IRS filing deadlines</a></li>
          <li><strong>Roth IRA milestones</strong><p>Use the provider guidance to check current contribution and eligibility rules.</p>
            <a href="https://www.irs.gov/retirement-plans/roth-iras" rel="noopener noreferrer" target="_blank">IRS Roth IRA guidance</a></li>
          <li><strong>Emergency savings</strong><p>Choose a target based on your own expenses and the interruptions you want to cover.</p>
            <a href="https://www.consumerfinance.gov/an-essential-guide-to-building-an-emergency-fund/" rel="noopener noreferrer" target="_blank">CFPB emergency fund guide</a></li>
        </ul>
      </Section>
    </div>
    <Reminders workspace={workspace} refresh={refresh} />
  </div>;
}
