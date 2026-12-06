export interface Message {
  id: number;
  role: "user" | "assistant";
  content: string;
}

export interface Reminder {
  id: number;
  title: string;
  due: number;
  kind: string;
  ready: 0 | 1;
}

export interface Capture {
  id: number;
  at: number;
  body: string;
}

export interface Approval {
  id: string;
  summary: string;
  expires: number;
}

export interface DashboardState {
  history: Message[];
  reminders: Reminder[];
  captures: Capture[];
  approvals: Approval[];
  muse_bridge?: boolean;
  voice_capture?: boolean;
}

export type ChatEvent =
  | { type: "delta"; text: string }
  | { type: "notice" | "error"; message: string }
  | { type: "approval"; id: string; summary: string }
  | { type: "done"; model: string };

const prefix = "/v1/dashboard";

export class RequestError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message);
  }
}

export async function request<T>(path: string, body?: object): Promise<T> {
  const options: RequestInit = { cache: "no-store", credentials: "same-origin" };
  if (body !== undefined) {
    options.method = "POST";
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  const response = await fetch(prefix + path, options);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const detail = typeof data.detail === "string" ? data.detail : "Jarvis could not complete this request.";
    throw new RequestError(response.status, detail);
  }
  return response.json();
}

export function connect(path: "/chat" | "/reminders" | "/voice"): WebSocket {
  const url = new URL(prefix + path, window.location.href);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return new WebSocket(url);
}
