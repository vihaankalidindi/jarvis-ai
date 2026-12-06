import { request } from "./api";
import { type RecordSource, text, useRead } from "./planning";

export const develop = <T,>(path: string, body?: object) => request<T>("/development" + path, body);
export const useDevelopment = <T,>(path: string, dependency?: unknown) => useRead<T>("/development" + path, dependency);

export const stages = {
  researching: "Researching", applied: "Applied", interviewing: "Interviewing",
  offer: "Offer", rejected: "Rejected", withdrawn: "Withdrawn",
} as const;
export type Stage = keyof typeof stages;

export const deadlineKinds = {
  application: "Application", scholarship: "Scholarship", career_fair: "Career fair", recruiting_season: "Recruiting season",
} as const;
export const materialKinds = { resume: "Resume", cover_letter: "Cover letter" } as const;
export const labKinds = { readme: "README", writeup: "Write-up", blog: "Blog post", portfolio: "Portfolio page" } as const;
export const labCategories = {
  monitoring: "Monitoring", hardening: "Hardening", access_review: "Access review", recovery: "Recovery",
  risk: "Risk assessment", other: "Other defensive project",
} as const;
export const tracks = {
  internship: "Internship", security_analyst: "Security analyst", risk_analyst: "Risk analyst", security_lead: "Security lead",
} as const;
export const levels = ["Unrated", "Learning", "Can practice", "Independent", "Can lead"] as const;
export type MaterialKind = keyof typeof materialKinds;
export type LabKind = keyof typeof labKinds;
export type LabCategory = keyof typeof labCategories;
export type Track = keyof typeof tracks;

export interface Snapshot<T> {
  id: string;
  payload: T;
  source: RecordSource;
}

export interface Posting {
  organization: string;
  title: string;
  url: string;
  summary: string | null;
  location: string | null;
  due_at: string | null;
}

export interface RoleDraft {
  organization: string;
  title: string;
  stage: Stage;
  url: string | null;
  location: string | null;
  contact: string | null;
  notes: string | null;
  description: string;
  applied_on: string | null;
  due_at: string | null;
}

export interface Role extends RoleDraft {
  id: number;
  created: number;
  updated: number;
  revision: number;
  follow_up_at: number | null;
}

export interface Deadline {
  id: string;
  fingerprint: string;
  category: keyof typeof deadlineKinds;
  title: string;
  organization: string;
  due_at: string;
  url: string;
  source: RecordSource;
  verified_at: number | null;
  verification_state: "confirmed" | "check_source";
}

export interface CareerBoard {
  roles: Role[];
  postings: Snapshot<Posting>[];
  deadlines: Deadline[];
}

export interface RoleEvidence {
  history: { stage: Stage; at: number; source: string; reference: string | null }[];
  updates: Snapshot<{ status: Exclude<Stage, "researching"> | "interested"; updated_at: string }>[];
  mail: (Snapshot<{ subject: string; sender_label: string; received_at: string; summary: string }> & { suggested_stage: Stage | null })[];
}

export interface Keywords {
  matched: string[];
  missing: string[];
}

export interface DraftVersion {
  id: number;
  kind: MaterialKind | LabKind;
  version: number;
  text: string;
  keywords: Keywords | null;
  saved_at: number;
}

export interface Question {
  id: string;
  category: "behavioral" | "technical";
  prompt: string;
}

export interface Feedback {
  question: Question;
  covered: string[];
  improve: string[];
}

export interface RoadmapStep {
  stage: string;
  roles: string;
  direction: string;
  evidence: string;
  sources: { title: string; url: string; checked_on: string }[];
}

export interface Skill {
  id: number;
  name: string;
  level: number;
  updated: number;
  evidence: { id: number; kind: string; title: string; details: string; url: string | null; project_id: number | null; added: number }[];
}

export interface SkillBoard {
  skills: Skill[];
  gaps: { name: string; current: number; target: number; evidence_count: number }[];
}

export interface ProjectItem {
  id: number;
  title: string;
  objective: string;
  category: LabCategory;
}

export interface Project extends ProjectItem {
  created: number;
  updated: number;
  revision: number;
  milestones: { id: number; title: string; due_on: string | null; done: boolean }[];
  log: { id: number; title: string; details: string; added: number }[];
}

export interface LearningSource {
  id: string;
  kind: "note" | "document";
  title: string;
  text: string;
  source: RecordSource;
}

export interface Certification {
  id: number;
  title: string;
  target_on: string | null;
  notes: string | null;
  total: number;
  due: number;
}

export interface StudyBoard {
  plans: Certification[];
  assignments: Snapshot<{ title: string; course: string; due_at: string | null; completed: boolean }>[];
}

export interface CardDraft {
  prompt: string;
  answer: string;
}

export interface Card extends CardDraft {
  id: number;
  revision: number;
  due_on: string;
  interval_days: number;
  source_name: string | null;
  source_at: number | null;
}

export interface Quiz {
  card_id: number;
  prompt: string;
  choices: string[];
}

export function optional(values: FormData, key: string) {
  return text(values, key) || null;
}

export function dateInput(value?: number | string | null) {
  if (!value) return "";
  const date = new Date(typeof value === "number" ? value * 1000 : value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

export function utcDate(values: FormData, key: string) {
  const value = text(values, key);
  return value ? new Date(value).toISOString() : null;
}

export function available(source: RecordSource) {
  return source.freshness !== "stale" && !source.conflict;
}
