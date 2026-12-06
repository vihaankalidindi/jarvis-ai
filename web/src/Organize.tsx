import { CalendarDays, Clock3, ContactRound, GraduationCap, Mail, Users } from "lucide-react";
import { useState } from "react";
import { PlanForm, ReadState, Section, SourceLine } from "./Briefing";
import { request } from "./api";
import { type RecordSource, day, instant, useRead } from "./planning";

const api = <T,>(path: string, data?: object) => request<T>("/organize" + path, data);
type Saved<T> = { id: string; revision: number; value: T; source: RecordSource };
type Approval = { id?: string; summary?: string; text?: string };
type TimeView = {
  timezone: string;
  events: { title: string; start: string; end: string; location: string | null; source: RecordSource }[];
  assignments: { course: string; title: string; due_at: string | null; completed: boolean; source: RecordSource }[];
  grades: { course: string; title: string; score: string; maximum: string; source: RecordSource }[];
  focus: { title: string; start: string; end: string; reason: string }[];
};
type Contact = {
  name: string; organization: string | null; met_at: string | null; cares_about: string | null;
  can_help_me: string | null; can_help_them: string | null; event_notes: string | null; next_contact_on: string | null;
};
type Followup = { contact_id: string; kind: string; due_on: string; context: string | null; done: boolean };
type Message = { contact_id: string; kind: string; subject: string; body: string };
type Network = {
  contacts: (Saved<Contact> & { last_contact: string | null; last_source: RecordSource | null })[];
  followups: Saved<Followup>[];
  drafts: Saved<Message>[];
};
const value = (form: FormData, name: string) => String(form.get(name) ?? "").trim();
const optional = (form: FormData, name: string) => value(form, name) || null;

function Action({ result, clear, changed }: { result: Approval | null; clear: () => void; changed?: () => void }) {
  const [error, setError] = useState("");
  const [answer, setAnswer] = useState("");
  if (!result) return null;
  if (!result.id) return <p role="status">{result.text}</p>;
  async function decide(approved: boolean) {
    try {
      const outcome = await request<{ result: string }>("/approvals/" + result!.id, { approved });
      setAnswer(outcome.result);
      changed?.();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not complete approval.");
    }
  }
  return <div className="panel plan-section">
    <strong>Review action</strong><p>{result.summary}</p>
    {answer ? <p role="status">{answer} <button className="button secondary" onClick={clear}>Close</button></p> : <div className="plan-controls">
      <button className="button primary" onClick={() => void decide(true)}>Approve this action</button>
      <button className="button secondary" onClick={() => void decide(false)}>Decline</button>
    </div>}
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}

function CalendarPanel() {
  const { data, error, refresh } = useRead<TimeView>("/organize/time");
  const [approval, setApproval] = useState<Approval | null>(null);
  const [direct, setDirect] = useState("");
  if (!data) return <ReadState error={error} retry={refresh} />;
  return <div className="goal-layout money-layout">
    <div className="plan-stack">
      <Section title="Coming up" icon={<CalendarDays size={18} />}>
        <button className="button secondary" onClick={() => void api<Approval>("/time/direct").then(
          (item) => setDirect(item.text ?? ""), (failure) => setDirect(String(failure)),
        )}>Read connected calendar</button>
        {direct && <p role="status" className="organize-direct">{direct}</p>}
        {data.events.length ? <ul className="plan-list">{data.events.map((item) => <li key={item.start + item.title}>
          <strong>{item.title}</strong>
          <p>{instant(item.start, data.timezone)} – {instant(item.end, data.timezone)}</p>
          {item.location && <p className="plan-meta">{item.location}</p>}
          <SourceLine source={item.source} />
        </li>)}</ul> : <p className="plan-empty">Calendar events from your approved sources appear here.</p>}
      </Section>
      <Section title="Coursework" icon={<GraduationCap size={18} />}>
        {data.assignments.map((item) => <div className="organize-row" key={item.course + item.title}>
          <strong>{item.course} · {item.title}</strong>
          <p className="plan-meta">{item.completed ? "Completed" : item.due_at ? `Due ${instant(item.due_at, data.timezone)}` : "Date unavailable"}</p>
          <SourceLine source={item.source} />
        </div>)}
        {data.grades.map((item) => <div className="organize-row" key={item.course + item.title}>
          <strong>{item.course} · {item.title}</strong><p className="plan-meta">{item.score} / {item.maximum}</p>
          <SourceLine source={item.source} />
        </div>)}
        {!data.assignments.length && !data.grades.length && <p className="plan-empty">Assignments and grades from your approved sources appear here.</p>}
      </Section>
    </div>
    <div className="plan-stack">
      <Section title="Protected focus" icon={<Clock3 size={18} />}>
        <p className="plan-meta">Suggested 75-minute blocks avoid the imported calendar. Review each block before adding it.</p>
        {data.focus.length ? <ul className="plan-list">{data.focus.map((item) => <li key={item.start}>
          <strong>{item.title}</strong><p>{instant(item.start, data.timezone)} – {instant(item.end, data.timezone)}</p>
          <p className="plan-meta">{item.reason}</p>
          <button className="button secondary" onClick={() => void api<Approval>("/time/propose", item).then(setApproval)}>
            Review calendar addition
          </button>
        </li>)}</ul> : <p className="plan-empty">Add an open action or import upcoming coursework to get focus suggestions.</p>}
      </Section>
      <Section title="Draft a calendar event" icon={<CalendarDays size={18} />}>
        <PlanForm submit="Review calendar addition" save={async (form) => {
          setApproval(await api<Approval>("/time/propose", {
            title: value(form, "title"), start: new Date(value(form, "start")).toISOString(),
            end: new Date(value(form, "end")).toISOString(), reason: "Owner drafted event",
          }));
        }}>
          <label>Title<input name="title" required maxLength={200} /></label>
          <label>Start<input name="start" type="datetime-local" required /></label>
          <label>End<input name="end" type="datetime-local" required /></label>
        </PlanForm>
      </Section>
      <Action key={approval?.id} result={approval} clear={() => setApproval(null)} changed={refresh} />
    </div>
  </div>;
}

function NetworkPanel() {
  const { data, error, refresh } = useRead<Network>("/organize/network");
  const [selected, setSelected] = useState("");
  const [approval, setApproval] = useState<Approval | null>(null);
  if (!data) return <ReadState error={error} retry={refresh} />;
  async function save(path: string, payload: object, existing?: { id: string; revision: number }) {
    await api(path, { id: existing?.id ?? crypto.randomUUID(), revision: existing?.revision ?? 0, value: payload });
    refresh();
  }
  const contact = data.contacts.find((item) => item.id === selected);
  return <div className="goal-layout money-layout">
    <div className="plan-stack">
      <Section title="People" icon={<Users size={18} />}>
        {data.contacts.length ? <ul className="plan-list">{data.contacts.map((item) => <li key={item.id}>
          <button className="organize-contact" onClick={() => setSelected(item.id)}>{item.value.name}</button>
          {item.value.organization && <p className="plan-meta">{item.value.organization}</p>}
          {item.value.met_at && <p className="plan-meta">Met at {item.value.met_at}</p>}
          {item.value.next_contact_on && <p className="plan-meta">Next contact {day(item.value.next_contact_on)}</p>}
          {item.last_contact && <p className="plan-meta">Last contact {instant(item.last_contact)}</p>}
          {item.last_source && <SourceLine source={item.last_source} />}
          <SourceLine source={item.source} />
          {selected === item.id && <div className="organize-context">
            {item.value.cares_about && <p>They care about · {item.value.cares_about}</p>}
            {item.value.can_help_me && <p>They can help me · {item.value.can_help_me}</p>}
            {item.value.can_help_them && <p>I can help them · {item.value.can_help_them}</p>}
            {item.value.event_notes && <p>Event notes · {item.value.event_notes}</p>}
          </div>}
        </li>)}</ul> : <p className="plan-empty">Add someone you met to keep the context together.</p>}
      </Section>
      <Section title="Follow-ups" icon={<Clock3 size={18} />}>
        {data.followups.map((item) => <div className="organize-row" key={item.id}>
          <strong>{item.value.kind.replaceAll("_", " ")} · {data.contacts.find((person) => person.id === item.value.contact_id)?.value.name}</strong>
          <p className="plan-meta">{day(item.value.due_on)}{item.value.done ? " · Done" : ""}</p>
          {item.value.context && <p>{item.value.context}</p>}
          <SourceLine source={item.source} />
          {!item.value.done && <button className="button secondary" onClick={() => void api<Approval>(
            "/network/followups/" + item.id + "/remind", {},
          ).then(setApproval)}>Review reminder</button>}
          {!item.value.done && <button className="button secondary" onClick={() => void save(
            "/network/followups", { ...item.value, done: true }, item,
          )}>Mark done</button>}
        </div>)}
        {!data.followups.length && <p className="plan-empty">Schedule a follow-up, thank-you, reconnect, or event preparation.</p>}
      </Section>
      <Section title="Message drafts" icon={<Mail size={18} />}>
        {data.drafts.map((item) => <details key={item.id} className="organize-row">
          <summary>{item.value.subject}</summary>
          <p className="plan-meta">{item.value.kind.replaceAll("_", " ")}</p><p>{item.value.body}</p>
          <SourceLine source={item.source} />
        </details>)}
        {!data.drafts.length && <p className="plan-empty">Write a draft for your review.</p>}
      </Section>
    </div>
    <div className="plan-stack">
      <Section title="Add a contact" icon={<ContactRound size={18} />}>
        <PlanForm submit="Save contact" reset save={(form) => save("/network/contacts", {
          name: value(form, "name"), organization: optional(form, "organization"), met_at: optional(form, "met_at"),
          cares_about: optional(form, "cares_about"), can_help_me: optional(form, "can_help_me"),
          can_help_them: optional(form, "can_help_them"), event_notes: optional(form, "event_notes"),
          next_contact_on: optional(form, "next_contact_on"),
        })}>
          <label>Name<input name="name" required maxLength={240} /></label>
          <label>Organization<input name="organization" maxLength={240} /></label>
          <label>How you met<input name="met_at" maxLength={240} /></label>
          <label>What they care about<textarea name="cares_about" rows={2} /></label>
          <label>How they can help<textarea name="can_help_me" rows={2} /></label>
          <label>How you can help<textarea name="can_help_them" rows={2} /></label>
          <label>Event or career fair notes<textarea name="event_notes" rows={2} /></label>
          <label>Next contact date<input name="next_contact_on" type="date" /></label>
        </PlanForm>
      </Section>
      {contact && <>
        <Section title={"Update " + contact.value.name} icon={<ContactRound size={18} />}>
          <PlanForm key={contact.id + ":" + contact.revision} submit="Save contact changes" save={(form) => save("/network/contacts", {
            name: value(form, "name"), organization: optional(form, "organization"), met_at: optional(form, "met_at"),
            cares_about: optional(form, "cares_about"), can_help_me: optional(form, "can_help_me"),
            can_help_them: optional(form, "can_help_them"), event_notes: optional(form, "event_notes"),
            next_contact_on: optional(form, "next_contact_on"),
          }, contact)}>
            <label>Name<input name="name" required defaultValue={contact.value.name} /></label>
            <label>Organization<input name="organization" defaultValue={contact.value.organization ?? ""} /></label>
            <label>How you met<input name="met_at" defaultValue={contact.value.met_at ?? ""} /></label>
            <label>What they care about<textarea name="cares_about" rows={2} defaultValue={contact.value.cares_about ?? ""} /></label>
            <label>How they can help<textarea name="can_help_me" rows={2} defaultValue={contact.value.can_help_me ?? ""} /></label>
            <label>How you can help<textarea name="can_help_them" rows={2} defaultValue={contact.value.can_help_them ?? ""} /></label>
            <label>Event or career fair notes<textarea name="event_notes" rows={2} defaultValue={contact.value.event_notes ?? ""} /></label>
            <label>Next contact date<input name="next_contact_on" type="date" defaultValue={contact.value.next_contact_on ?? ""} /></label>
          </PlanForm>
        </Section>
        <Section title={"Plan follow-up with " + contact.value.name} icon={<Clock3 size={18} />}>
          <PlanForm submit="Save follow-up" reset save={(form) => save("/network/followups", {
            contact_id: contact.id, kind: value(form, "kind"), due_on: value(form, "due_on"),
            context: optional(form, "context"),
          })}>
            <label>Reason<select name="kind">
              <option value="follow_up">Follow up</option><option value="thank_you">Thank you</option>
              <option value="reconnect">Reconnect</option><option value="event_prep">Event preparation</option>
            </select></label>
            <label>Date<input name="due_on" type="date" required /></label>
            <label>Context<textarea name="context" rows={2} /></label>
          </PlanForm>
        </Section>
        <Section title="Write a message draft" icon={<Mail size={18} />}>
          <PlanForm submit="Save private draft" reset save={(form) => save("/network/drafts", {
            contact_id: contact.id, kind: value(form, "kind"), subject: value(form, "subject"),
            body: value(form, "body"),
          })}>
            <label>Message type<select name="kind"><option value="linkedin">LinkedIn</option>
              <option value="thank_you">Thank you</option><option value="informational_interview">Informational interview</option></select></label>
            <label>Subject<input name="subject" required maxLength={240} /></label>
            <label>Draft<textarea name="body" required rows={5} maxLength={4000} /></label>
          </PlanForm>
        </Section>
      </>}
      <Action key={approval?.id} result={approval} clear={() => setApproval(null)} changed={refresh} />
    </div>
  </div>;
}

export function Organize({ available }: { available: boolean }) {
  const [tab, setTab] = useState<"time" | "network">("time");
  if (!available) return <Section title="Set up Organizer" icon={<CalendarDays size={18} />}>
    <p>Initialize the encrypted bridge store and start Jarvis with <code>JARVIS_MUSE=1</code>.</p>
  </Section>;
  return <div className="plan-page organize-page">
    <nav className="plan-tabs" aria-label="Organizer tools">
      <button aria-pressed={tab === "time"} onClick={() => setTab("time")}>Time & focus</button>
      <button aria-pressed={tab === "network"} onClick={() => setTab("network")}>Relationships</button>
    </nav>
    {tab === "time" ? <CalendarPanel /> : <NetworkPanel />}
  </div>;
}
