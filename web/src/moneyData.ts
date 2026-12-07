import { request } from "./api";
import { type RecordSource, useRead } from "./planning";

export const finance = <T,>(path: string, body?: object) => request<T>("/money" + path, body);
export const useMoney = (path: string) => useRead<MoneyWorkspace>("/money" + path);

type Amount = string;

export interface Balance {
  account_label: string;
  balance: Amount;
  currency: string;
  source: RecordSource;
}

export interface CashMonth {
  month: string;
  transactions: number;
  income: Amount;
  spending: Amount;
  net: Amount;
  savings_rate: Amount | null;
  net_contributions: Amount;
  transfers: number;
  sources: RecordSource[];
}

export interface Position {
  account: string;
  symbol: string;
  quantity: Amount;
  value: Amount | null;
  valuation: "quote" | "statement" | "unpriced";
  holding_source: RecordSource;
  quote_source: RecordSource | null;
  quoted_at: string | null;
}

export interface InvestmentReport {
  valued_total: Amount | null;
  unpriced: number;
  positions: Position[];
  allocation: { symbol: string; value: Amount; percentage: Amount | null; sources: RecordSource[] }[];
  contributions: { net: Amount; entries: number; sources: RecordSource[] };
  sources: RecordSource[];
}

export interface MoneyReport {
  currency: string;
  currencies: string[];
  month: string;
  timezone: string;
  balances: {
    net_worth: Amount | null; assets: Amount | null; liabilities: Amount | null;
    accounts: Balance[]; sources: RecordSource[];
  };
  cash: CashMonth;
  trend: CashMonth[];
  spending: { category: string; amount: Amount; sources: RecordSource[] }[];
  activity: {
    id: string; description: string; account_label: string; posted_at: string; amount: Amount;
    category: string | null; classification: string; source: RecordSource;
  }[];
  subscriptions: {
    merchant: string; account: string; cadence: "monthly" | "annual" | "unconfirmed";
    latest_amount: Amount; latest_on: string; charges: number; flagged: boolean; sources: RecordSource[];
  }[];
  investments: InvestmentReport;
}

export interface SavingsGoal {
  id: string;
  revision: number;
  title: string;
  currency: string;
  target: Amount;
  progress: Amount | null;
  saved: Amount | null;
  account_label: string | null;
  due_on: string | null;
  source: RecordSource;
}

export const reminderCategories = {
  contribution: "Contribution check-in",
  tax: "Tax deadline",
  account: "Account milestone",
  emergency_fund: "Emergency fund check-in",
} as const;

export interface MoneyReminder {
  id: string;
  title: string;
  category: keyof typeof reminderCategories;
  first_at: string;
  frequency: "once" | "monthly" | "quarterly" | "yearly";
  occurrences: number;
  dates: string[];
  cancelled: boolean;
  notes: string | null;
}

export interface MoneyWorkspace {
  report: MoneyReport;
  goals: SavingsGoal[];
  reminders: MoneyReminder[];
}

export const scenarios = {
  conservative: "Conservative",
  expected: "Expected",
  optimistic: "Optimistic",
} as const;
export type Scenario = keyof typeof scenarios;

export interface Projection {
  assumptions: {
    currency: string; starting_value: Amount; monthly_contribution: Amount; years: number;
    conservative: Amount; expected: Amount; optimistic: Amount;
  };
  points: ({ year: number; paid_in: Amount } & Record<Scenario, Amount>)[];
  calculated_at: string;
}

export const recordKinds = {
  transaction: "Transactions",
  account_balance: "Balances",
  holding: "Holdings",
  price_quote: "Quotes",
} as const;
export type RecordKind = keyof typeof recordKinds;

export interface Upload {
  format: "csv" | "ofx";
  record_type: RecordKind;
  content: string;
  account_label: string | null;
  currency: string;
  as_of: string | null;
}

export interface ImportPreview {
  approval: string;
  counts: Partial<Record<RecordKind, number>>;
  samples: {
    type: RecordKind;
    observed_at: string;
    payload: {
      description?: string; account_label?: string; symbol?: string;
      amount?: Amount; balance?: Amount; value?: Amount | null; quantity?: Amount; price?: Amount;
      currency: string;
    };
  }[];
}

export function money(value: Amount | null | undefined, currency: string) {
  return value == null ? "—" : new Intl.NumberFormat(undefined, { style: "currency", currency }).format(Number(value));
}

export function percent(value: Amount | null) {
  return value == null ? "—" : new Intl.NumberFormat(undefined, {
    style: "percent", maximumFractionDigits: 1,
  }).format(Number(value) / 100);
}

export function monthLabel(value: string, long = false) {
  return new Intl.DateTimeFormat(undefined, {
    month: long ? "long" : "short", year: long ? "numeric" : "2-digit", timeZone: "UTC",
  }).format(new Date(value + "-01T00:00:00Z"));
}
