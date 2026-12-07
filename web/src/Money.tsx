import { ArrowDownLeft, ArrowUpRight, ChartNoAxesColumnIncreasing, CircleDollarSign, CreditCard, Landmark, ListChecks, PieChart, RefreshCw, Wallet } from "lucide-react";
import { useState } from "react";
import { PlanForm, ReadState, Section, SourceLine } from "./Briefing";
import { MoneyImport } from "./MoneyImport";
import { MoneyPlansPanel } from "./MoneyPlans";
import {
  type MoneyReport, type Projection, type Scenario, finance, money, monthLabel, percent, scenarios, useMoney,
} from "./moneyData";
import { type RecordSource, day, instant, text } from "./planning";

export function MoneySources({ sources }: { sources: RecordSource[] }) {
  return <>{sources.map((source) => <SourceLine key={source.name} source={source} />)}</>;
}

function Trend({ report, select }: { report: MoneyReport; select: (month: string) => void }) {
  const largest = Math.max(1, ...report.trend.flatMap((month) => [Number(month.income), Number(month.spending)]));
  return <Section title="Six-month cash flow" icon={<ChartNoAxesColumnIncreasing size={18} />}>
    <div className="money-legend"><span><i /> Income</span><span><i /> Net spending</span></div>
    <ul className="money-trend">
      {report.trend.map((item) => <li key={item.month}>
        <button type="button" className="money-month" onClick={() => select(item.month)}
          aria-pressed={item.month === report.month}>{monthLabel(item.month)}</button>
        {item.transactions ? <div className="money-trend-values">
          <div><meter aria-label="Income" value={Math.max(0, Number(item.income))} max={largest} />
            <span>{money(item.income, report.currency)}</span></div>
          <div><meter aria-label="Net spending" className="outflow" value={Math.max(0, Number(item.spending))} max={largest} />
            <span>{money(item.spending, report.currency)}</span></div>
          <MoneySources sources={item.sources} />
        </div> : <p className="plan-empty">No imported activity</p>}
      </li>)}
    </ul>
  </Section>;
}

function Overview({ report, select }: { report: MoneyReport; select: (month: string) => void }) {
  const { currency, cash, balances, spending, activity, subscriptions } = report;
  const positive = Number(cash.net) >= 0;
  const max = Math.max(1, ...spending.map((item) => Math.abs(Number(item.amount))));
  return <>
    <div className="money-metrics">
      <section className="panel money-metric money-primary">
        <p><Landmark size={17} /> Net worth</p>
        <strong>{money(balances.net_worth, currency)}</strong>
        {balances.accounts.length ? <>
          <span>Assets {money(balances.assets, currency)} · Debt {money(balances.liabilities, currency)}</span>
          <MoneySources sources={balances.sources} />
        </> : <span>Import an account balance to start</span>}
      </section>
      <section className="panel money-metric">
        <p>{positive ? <ArrowUpRight size={17} /> : <ArrowDownLeft size={17} />} Cash flow</p>
        <strong>{money(cash.transactions ? cash.net : null, currency)}</strong>
        <span>{monthLabel(report.month, true)} · {cash.transactions} records</span>
        <MoneySources sources={cash.sources} />
      </section>
      <section className="panel money-metric">
        <p><Wallet size={17} /> Savings rate</p>
        <strong>{percent(cash.savings_rate)}</strong>
        <span>Net cash flow as a share of income</span>
        <MoneySources sources={cash.sources} />
      </section>
    </div>
    <div className="goal-layout money-layout">
      <div className="plan-stack">
        <Trend report={report} select={select} />
        <Section title="Account balances" icon={<Landmark size={18} />}>
          {balances.accounts.length ? <ul className="plan-list">{balances.accounts.map((item) => <li key={item.account_label}>
            <div className="plan-row"><strong>{item.account_label}</strong><span>{money(item.balance, currency)}</span></div>
            <p className="plan-meta">As of {instant(item.source.observed_at, report.timezone)}</p>
            <SourceLine source={item.source} />
          </li>)}</ul> : <p className="plan-empty">Balances from Muse and statements appear here.</p>}
        </Section>
      </div>
      <div className="plan-stack">
        <Section title="Spending by category" icon={<PieChart size={18} />}>
          {spending.length ? <ul className="plan-list">{spending.map((item) => <li key={item.category}>
            <div className="plan-row"><strong>{item.category}</strong><span>{money(item.amount, currency)}</span></div>
            <meter className="money-meter" aria-label={item.category + " spending"} value={Math.abs(Number(item.amount))} max={max} />
            <MoneySources sources={item.sources} />
          </li>)}</ul> : <p className="plan-empty">Import transactions for this month to see spending.</p>}
        </Section>
        <Section title="Subscription review" icon={<CreditCard size={18} />}>
          {subscriptions.length ? <ul className="plan-list">{subscriptions.map((item) => <li key={item.account + "/" + item.merchant}>
            <div className="plan-row"><strong>{item.merchant}</strong><span>{money(item.latest_amount, currency)}</span></div>
            <p className="plan-meta">{item.account} · {item.cadence === "unconfirmed" ? "Tagged subscription" : `${item.cadence === "monthly" ? "Monthly" : "Annual"} pattern`}</p>
            <p className="plan-meta">{item.charges} charges · Latest {day(item.latest_on)}</p>
            <MoneySources sources={item.sources} />
          </li>)}</ul> : <p className="plan-empty">Tagged subscriptions and matching recurring charges appear here.</p>}
        </Section>
      </div>
    </div>
    <Section title="Statement activity" icon={<ListChecks size={18} />}>
      {activity.length ? <>
        <p className="plan-meta">{activity.length} of {cash.transactions} records · {cash.transfers} transfers excluded from cash flow</p>
        <ul className="plan-list money-activity">{activity.map((item) => <li key={item.id}>
          <div className="plan-row"><strong>{item.description}</strong><span>{money(item.amount, currency)}</span></div>
          <p className="plan-meta">{instant(item.posted_at, report.timezone)} · {item.account_label} · {item.category ?? item.classification}</p>
          <SourceLine source={item.source} />
        </li>)}</ul>
      </> : <p className="plan-empty">No transactions for this month.</p>}
    </Section>
  </>;
}

function ProjectionPanel({ currency, timezone }: { currency: string; timezone: string }) {
  const [result, setResult] = useState<Projection | null>(null);
  const [year, setYear] = useState(0);
  const point = result?.points[year];
  const max = point ? Math.max(1, ...Object.keys(scenarios).map((key) => Number(point[key as Scenario]))) : 1;
  return <Section title="Projection illustrations" icon={<ChartNoAxesColumnIncreasing size={18} />}>
    <p className="plan-empty money-intro">Compare hypothetical returns. The calculation compounds monthly and adds contributions at month-end.</p>
    <PlanForm submit="Compare projections" success="Illustration ready" save={async (values) => {
      const preview = await finance<Projection>("/projection", {
        currency, starting_value: text(values, "starting_value"), monthly_contribution: text(values, "monthly_contribution"),
        years: Number(text(values, "years")), conservative: text(values, "conservative"),
        expected: text(values, "expected"), optimistic: text(values, "optimistic"),
      });
      setResult(preview);
      setYear(preview.assumptions.years);
    }}>
      <div className="form-row">
        <label>Starting value<input name="starting_value" type="number" min="0" step="any" defaultValue="0" required /></label>
        <label>Monthly contribution<input name="monthly_contribution" type="number" min="0" step="any" defaultValue="0" required /></label>
      </div>
      <label>Years<input name="years" type="number" min="1" max="60" defaultValue="10" required /></label>
      <div className="money-rates">
        {Object.entries(scenarios).map(([key, label], index) => <label key={key}>{label} rate %
          <input name={key} type="number" min="-95" max="60" step="0.01" defaultValue={3 + index * 2} required /></label>)}
      </div>
    </PlanForm>
    {result && point && <div className="plan-editor money-projection">
      <p><strong>Year {year}</strong> · {money(point.paid_in, currency)} contributed</p>
      <label>Show year<input aria-label="Projection year" type="range" min="0" max={result.assumptions.years}
        value={year} onChange={(event) => setYear(Number(event.target.value))} /></label>
      <ul>
        {Object.entries(scenarios).map(([key, label]) => <li key={key}>
          <div className="plan-row"><span>{label} · {result.assumptions[key as Scenario]}%</span>
            <strong>{money(point[key as Scenario], currency)}</strong></div>
          <meter className="money-meter" aria-label={label + " projection"} value={Number(point[key as Scenario])} max={max} />
        </li>)}
      </ul>
      <small className="plan-source">Your assumptions · Calculated {instant(result.calculated_at, timezone)}</small>
    </div>}
  </Section>;
}

function Investing({ report }: { report: MoneyReport }) {
  const { investments, currency } = report;
  return <div className="goal-layout money-layout">
    <div className="plan-stack">
      <Section title="Holdings" icon={<Wallet size={18} />}>
        <div className="plan-row"><strong>{money(investments.valued_total, currency)}</strong><span className="plan-meta">Valued holdings</span></div>
        <MoneySources sources={investments.sources} />
        {!!investments.unpriced && <p className="plan-warning">
          {investments.unpriced} {investments.unpriced === 1 ? "holding needs" : "holdings need"} a valuation.
        </p>}
        {investments.positions.length ? <ul className="plan-list">{investments.positions.map((item) => <li key={item.account + "-" + item.symbol}>
          <div className="plan-row"><strong>{item.symbol}</strong><span>{money(item.value, currency)}</span></div>
          <p className="plan-meta">{item.account} · {item.quantity} units · {item.valuation === "quote" ? "Quote valuation" : item.valuation === "statement" ? "Statement value" : "Unpriced"}</p>
          <SourceLine source={item.holding_source} />
          {item.quote_source && <div className="money-quote">
            <p className="plan-meta">Quote as of {instant(item.quoted_at ?? item.quote_source.observed_at, report.timezone)}</p><SourceLine source={item.quote_source} />
          </div>}
        </li>)}</ul> : <p className="plan-empty money-intro">Import holdings from Muse or a CSV statement.</p>}
      </Section>
      <Section title="Recorded contributions" icon={<ArrowUpRight size={18} />}>
        {investments.contributions.entries ? <>
          <strong>{money(investments.contributions.net, currency)}</strong>
          <p className="plan-meta">Net across {investments.contributions.entries} tagged contributions or withdrawals</p>
          <MoneySources sources={investments.contributions.sources} />
        </> : <p className="plan-empty">Tag an imported transaction as a contribution or withdrawal to track it here.</p>}
      </Section>
    </div>
    <div className="plan-stack">
      <Section title="Allocation by symbol" icon={<PieChart size={18} />}>
        {investments.allocation.length ? <ul className="plan-list">{investments.allocation.map((item) => <li key={item.symbol}>
          <div className="plan-row"><strong>{item.symbol}</strong><span>{percent(item.percentage)} · {money(item.value, currency)}</span></div>
          <meter className="money-meter" aria-label={item.symbol + " allocation"} value={Number(item.percentage ?? 0)} max={100} />
          <MoneySources sources={item.sources} />
        </li>)}</ul> : <p className="plan-empty">Allocation uses holdings with a value.</p>}
      </Section>
      <ProjectionPanel currency={currency} timezone={report.timezone} key={currency} />
    </div>
  </div>;
}

function Workspace() {
  const [month, setMonth] = useState("");
  const [currency, setCurrency] = useState("");
  const [tab, setTab] = useState<"overview" | "investments" | "plans" | "import">("overview");
  const filters = new URLSearchParams();
  if (month) filters.set("month", month);
  if (currency) filters.set("currency", currency);
  const { data, error, refresh } = useMoney(filters.size ? `?${filters}` : "");
  const report = data?.report;
  const currencies = Array.from(new Set([report?.currency ?? "USD", ...(report?.currencies ?? []), "USD", "CAD", "EUR", "GBP"]));
  return <div className="plan-page money-page">
    <div className="panel plan-section plan-filter money-filters">
      <label>Currency<select value={currency || report?.currency || "USD"} onChange={(event) => setCurrency(event.target.value)}>
        {currencies.map((code) => <option key={code} value={code}>{code}</option>)}
      </select></label>
      <label className="money-period">Activity month<input type="month" value={month || report?.month || ""} min="1900-01" max="2199-12"
        onChange={(event) => setMonth(event.target.value)} /></label>
      <button className="button secondary" type="button" onClick={refresh}><RefreshCw size={15} /> Refresh report</button>
    </div>
    <nav className="plan-tabs" aria-label="Money tools">
      {Object.entries({ overview: "Overview", investments: "Investments", plans: "Goals & reminders", import: "Import" }).map(([value, label]) =>
        <button type="button" key={value} aria-pressed={tab === value} onClick={() => setTab(value as typeof tab)}>{label}</button>)}
    </nav>
    {tab === "import" ? <MoneyImport currency={currency || report?.currency || "USD"} refresh={refresh} />
      : !data ? <ReadState error={error} retry={refresh} /> : <>
        {error && <p className="error" role="alert">{error}</p>}
        {tab === "overview" && <Overview report={data.report} select={setMonth} />}
        {tab === "investments" && <Investing report={data.report} />}
        {tab === "plans" && <MoneyPlansPanel workspace={data} refresh={refresh} />}
      </>}
  </div>;
}

export function MoneyPanel({ available }: { available: boolean }) {
  if (available) return <Workspace />;
  return <Section title="Set up Money" icon={<CircleDollarSign size={18} />}>
    <p>Initialize the encrypted bridge store and start the dashboard with <code>JARVIS_MUSE=1</code> to use Money.</p>
    <p className="plan-meta money-intro">The Money guide has the setup commands for local files and Muse sources.</p>
  </Section>;
}
