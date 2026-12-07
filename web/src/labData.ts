import { request } from "./api";
import { type Snapshot } from "./developmentData";
import { type RecordSource, useRead } from "./planning";

export const lab = <T,>(path: string, body?: object) => request<T>("/lab" + path, body);
export const useLab = <T,>(path: string) => useRead<T>("/lab" + path);

export interface LabRecord<T> {
  id: string;
  revision: number;
  value: T;
  source: RecordSource;
}

export const rubricFields = {
  market: "Market size",
  advantage: "Your advantage",
  speed: "Time to first sale",
  cost: "Startup cost",
  risk: "Risk",
  career: "Career fit",
} as const;

export type Scores = Record<keyof typeof rubricFields, number>;

export interface IncomeProject {
  title: string;
  summary: string;
  stage: string;
  scores: Scores | null;
  reserve: string | null;
  currency: string;
  ledger_label: string | null;
}

export interface RankedProject extends LabRecord<IncomeProject> {
  score: number | null;
}

export interface Idea {
  title: string;
  summary: string;
}

export interface IncomeOverview {
  day: string;
  rubric: Record<string, number>;
  projects: RankedProject[];
  ideas: Snapshot<Idea>[];
}

export interface Experiment {
  title: string;
  hypothesis: string;
  cheapest_test: string;
  metric: string;
  cost_limit: string | null;
  time_limit_hours: string | null;
  due_on: string | null;
  result: string | null;
  decision: string;
}

export interface Ledger {
  title: string;
  kind: "income" | "expense" | "hours";
  amount: string;
  day: string;
  currency: string;
}

export interface LedgerRow extends Omit<LabRecord<Ledger>, "revision"> {
  revision: number | null;
}

export interface Lead {
  name: string;
  organization: string | null;
  contact: string | null;
  stage: string;
  follow_up: string | null;
  notes: string | null;
}

export interface Outreach {
  lead_id: string;
  subject: string;
  body: string;
}

export interface ProjectDetail {
  project: RankedProject;
  day: string;
  revenue: {
    income: string;
    expense: string;
    net: string;
    hours: string;
    effective_hourly: string | null;
    net_burn_30d: string;
    runway_months: string | null;
    count: number;
    sources: RecordSource[];
  };
  ledger: LedgerRow[];
  experiments: LabRecord<Experiment>[];
  leads: LabRecord<Lead>[];
  drafts: LabRecord<Outreach>[];
}

export interface Watch {
  kind: "company" | "role" | "topic" | "industry";
  term: string;
  active: boolean;
}

export interface IntelligenceReport {
  week_start: string;
  previous_start: string;
  through: string;
  timezone: string;
  digest: { title: string; summary: string; published_at: string; source: RecordSource }[];
  watchlist: LabRecord<Watch>[];
  trends: {
    watch: LabRecord<Watch>;
    current_count: number;
    previous_count: number;
    signals: { title: string; kind: "news" | "role"; on: string; source: RecordSource }[];
  }[];
}

export type Focus = "company" | "market" | "technology";

export const evidenceKinds = {
  fact: "Source-reported facts",
  report: "News and listings",
  estimate: "Estimates",
  opinion: "Opinions",
} as const;

export interface Dossier {
  subject: string;
  focus: Focus;
  evidence: {
    number: number;
    kind: keyof typeof evidenceKinds;
    title: string;
    statement: string;
    published_on: string;
    source: RecordSource;
  }[];
  questions: string[];
  analysis: { text: string; references: number[] }[];
  analysis_status: "evidence" | "local" | "unavailable";
}
