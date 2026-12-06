import { useEffect, useState } from "react";
import { RequestError, request } from "./api";

export interface RecordSource {
  name: string;
  app: string | null;
  observed_at: string;
  fetched_at: string;
  freshness: "local" | "fresh" | "aging" | "stale";
  age_seconds: number;
  url: string | null;
  conflict: boolean;
}

export interface Objective {
  title: string;
  area: "life" | "career" | "wealth";
  horizon: "year" | "quarter" | "week";
  period_start: string;
  metric: string;
  baseline: number;
  target: number;
  parent_id: number | null;
}

export interface Goal extends Objective {
  id: number;
  current: number;
  updated: number;
}

export interface ActionDraft {
  title: string;
  details: string | null;
  goal_id: number | null;
  due_on: string | null;
  impact: number;
  minutes: number;
  learning: boolean;
}

export interface Action extends ActionDraft {
  id: number;
  status: "open" | "done" | "cut";
  created: number;
  updated: number;
}

export interface RankedAction extends ActionDraft {
  id: number | null;
  reason: string;
  goal_title: string | null;
  source: RecordSource;
}

export interface Decision {
  id: number;
  title: string;
  reasoning: string;
  expected: string;
  revisit_on: string;
  created: number;
  reviewed: number | null;
  outcome: string | null;
  lesson: string | null;
}

export interface Overview {
  day: string;
  goals: Goal[];
  actions: Action[];
  decisions: Decision[];
}

export interface Briefing {
  day: string;
  timezone: string;
  generated_at: string;
  daily_time: string | null;
  weekly_time: string | null;
  top: RankedAction[];
  calendar: { title: string; start: string; end: string; location: string | null; source: RecordSource }[];
  deadlines: { title: string; due_on: string; at: string | null; source: RecordSource }[];
  learning: RankedAction | null;
  news: { title: string; summary: string; published_at: string; source: RecordSource }[];
  health: string;
  decisions_due: Decision[];
}

export type Category = "goal" | "task" | "note" | "idea";

export interface InboxEntry {
  reference: string;
  title: string;
  text: string;
  suggested: Category;
  due_on: string | null;
  source: RecordSource;
}

export interface Match {
  id: string;
  title: string;
  excerpt: string;
  kind: "note" | "document" | "conversation";
  source: RecordSource;
}

export interface Mail {
  id: string;
  subject: string;
  sender_label: string;
  received_at: string;
  summary: string;
  source: RecordSource;
}

export type Cadence = "week" | "month" | "quarter";

export interface ReviewNotes {
  moved: string;
  stalled: string;
  cut: string;
  plan: string;
}

export interface Review {
  cadence: Cadence;
  start: string;
  end: string;
  completed: Action[];
  moved: { goal: Goal; before: number; after: number; at: number }[];
  stalled: Action[];
  cut: Action[];
  next_actions: Action[];
  notes: ReviewNotes | null;
}

export const plan = <T,>(path: string, body?: object) => request<T>("/planning" + path, body);

export function failureText(failure: unknown, fallback = "Could not reach Jarvis. Try again.") {
  return failure instanceof RequestError ? failure.message : fallback;
}

export function useRead<T>(path: string, dependency?: unknown) {
  const [version, setVersion] = useState(0);
  const [result, setResult] = useState<{ path: string; data: T | null; error: string }>({
    path: "", data: null, error: "",
  });
  useEffect(() => {
    let active = true;
    request<T>(path).then(
      (data) => { if (active) setResult({ path, data, error: "" }); },
      (error: unknown) => {
        if (active) setResult((previous) => ({
          path, data: previous.path === path ? previous.data : null, error: failureText(error),
        }));
      },
    );
    return () => { active = false; };
  }, [path, version, dependency]);
  return {
    data: result.path === path ? result.data : null,
    error: result.path === path ? result.error : "",
    refresh: () => setVersion((value) => value + 1),
  };
}

export function usePlan<T>(path: string, dependency?: unknown) {
  return useRead<T>("/planning" + path, dependency);
}

export function day(value: string, long = false) {
  return new Intl.DateTimeFormat(undefined, {
    month: long ? "long" : "short", day: "numeric", year: long ? "numeric" : undefined,
    weekday: long ? "long" : undefined, timeZone: "UTC",
  }).format(new Date(value + "T00:00:00Z"));
}

export function instant(value: string, timeZone?: string) {
  return new Intl.DateTimeFormat(undefined, {
    month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone,
  }).format(new Date(value));
}

export function clock(value: string, timeZone: string) {
  return new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit", timeZone })
    .format(new Date(value));
}

export function age(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)} hr ago`;
  return `${Math.floor(minutes / 1440)} days ago`;
}

export function localAge(seconds: number) {
  return age(Math.max(0, Math.floor(Date.now() / 1000 - seconds)));
}

export function text(values: FormData, key: string) {
  return String(values.get(key) ?? "").trim();
}

export function numberId(values: FormData, key: string) {
  const value = text(values, key);
  return value ? Number(value) : null;
}
