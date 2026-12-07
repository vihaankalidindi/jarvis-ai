import { BookOpen, ClipboardList, CodeXml, FilePenLine, FolderKanban, GraduationCap, Target } from "lucide-react";
import { useState } from "react";
import { PlanForm, ReadState, Section, SourceLine } from "./Briefing";
import { ActionButton, DraftVersions } from "./Career";
import {
  type Card, type CardDraft, type Certification, type DraftVersion, type LabCategory, type LabKind,
  type LearningSource, type Project, type ProjectItem, type Quiz, type Skill, type SkillBoard,
  type StudyBoard, type Track, available, develop, labCategories, labKinds, levels, optional, tracks, useDevelopment,
} from "./developmentData";
import { day, failureText, instant, localAge, numberId, text } from "./planning";

function LevelSelect({ value }: { value: number }) {
  return <label>Skill level<select name="level" defaultValue={value}>
    {levels.map((label, index) => <option key={label} value={index}>{label}</option>)}
  </select></label>;
}

function SkillEntry({ item, projects, refresh }: { item: Skill; projects: ProjectItem[]; refresh: () => void }) {
  return <li>
    <div className="plan-row"><strong>{item.name}</strong><span className="plan-meta">{levels[item.level]}</span></div>
    <progress max={4} value={item.level} aria-label={`${item.name} level`} />
    <small className="plan-source">Jarvis · {localAge(item.updated)}</small>
    {!!item.evidence.length && <ul className="plan-list skill-evidence">{item.evidence.map((evidence) => <li key={evidence.id}>
      <strong>{evidence.title}</strong><p>{evidence.details}</p>
      <small className="plan-source">Jarvis · {localAge(evidence.added)}</small>
      {evidence.url && <a className="development-link" href={evidence.url} target="_blank" rel="noopener noreferrer">Open evidence</a>}
    </li>)}</ul>}
    <details className="plan-expand">
      <summary>Update level</summary>
      <PlanForm submit="Save skill level" save={async (values) => {
        await develop("/skills", { name: item.name, level: Number(text(values, "level")) });
        refresh();
      }}><LevelSelect value={item.level} /></PlanForm>
    </details>
    <details className="plan-expand">
      <summary>Add evidence</summary>
      <PlanForm submit="Save evidence" reset save={async (values) => {
        await develop(`/skills/${item.id}/evidence`, {
          kind: text(values, "kind"), title: text(values, "title"), details: text(values, "details"),
          url: optional(values, "url"), project_id: numberId(values, "project_id"),
        });
        refresh();
      }}>
        <label>Evidence type<select name="kind"><option value="project">Project</option><option value="certification">Certification</option>
          <option value="writeup">Write-up</option><option value="coursework">Coursework</option></select></label>
        <label>Evidence title<input name="title" maxLength={240} required /></label>
        <label>What it demonstrates<textarea name="details" rows={2} maxLength={4000} required /></label>
        <label>Evidence link<input name="url" type="url" maxLength={240} /></label>
        <label>Related lab project<select name="project_id"><option value="">None</option>
          {projects.map((project) => <option key={project.id} value={project.id}>{project.title}</option>)}</select></label>
      </PlanForm>
    </details>
  </li>;
}

function Tracker() {
  const [track, setTrack] = useState<Track>("internship");
  const { data, error, refresh } = useDevelopment<SkillBoard>(`/skills?track=${track}`);
  const projects = useDevelopment<ProjectItem[]>("/projects");
  return <div className="goal-layout development-layout">
    <Section title="Skill evidence" icon={<Target size={18} />}>
      <PlanForm submit="Record skill" reset save={async (values) => {
        await develop("/skills", { name: text(values, "name"), level: Number(text(values, "level")) });
        refresh();
      }}>
        <div className="form-row">
          <label>Skill name<input name="name" maxLength={240} required list="skill-suggestions" />
            <datalist id="skill-suggestions">{data?.gaps.map((gap) => <option key={gap.name} value={gap.name} />)}</datalist>
          </label>
          <LevelSelect value={1} />
        </div>
      </PlanForm>
      {data ? <ul className="plan-list goal-card">
        {data.skills.map((item) => <SkillEntry key={item.id} item={item} projects={projects.data ?? []} refresh={refresh} />)}
      </ul> : <ReadState error={error} retry={refresh} />}
    </Section>
    <Section title="Gaps for your target role" icon={<ClipboardList size={18} />}>
      <div className="plan-filter development-filter">
        <label>Target role<select value={track} onChange={(event) => setTrack(event.target.value as Track)}>
          {Object.entries(tracks).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select></label>
      </div>
      {data ? <ul className="plan-list">{data.gaps.map((gap) => <li key={gap.name}>
        <div className="plan-row"><strong>{gap.name}</strong><span className={gap.current < gap.target ? "plan-warning" : "plan-meta"}>
          {gap.current < gap.target ? "Gap" : "At target"}
        </span></div>
        <p className="plan-meta">Current {levels[gap.current]} · Target {levels[gap.target]} · Evidence {gap.evidence_count}</p>
      </li>)}</ul> : <ReadState error={error} retry={refresh} />}
    </Section>
  </div>;
}

function LabCategorySelect({ value }: { value?: LabCategory }) {
  return <label>Project focus<select name="category" defaultValue={value}>
    {Object.entries(labCategories).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
  </select></label>;
}

function LabDrafts({ project }: { project: Project }) {
  const path = `/projects/${project.id}`;
  const versions = useDevelopment<DraftVersion[]>(path + "/drafts");
  const [preview, setPreview] = useState<{ kind: LabKind; text: string } | null>(null);
  return <Section title="Portfolio drafts" icon={<FilePenLine size={18} />}>
    <PlanForm submit="Generate project draft" success="Draft ready" save={async (values) => {
      setPreview(await develop<{ kind: LabKind; text: string }>(path + "/preview", { kind: text(values, "kind") }));
    }}>
      <label>Draft format<select name="kind">
        {Object.entries(labKinds).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>
    </PlanForm>
    {preview && <div className="plan-editor development-subtitle">
      <PlanForm submit="Save project draft" save={async (values) => {
        await develop(path + "/drafts", { kind: preview.kind, text: text(values, "draft") });
        versions.refresh();
      }}>
        <label>Editable project draft<textarea name="draft" rows={8} maxLength={16000} value={preview.text} required
          onChange={(event) => setPreview({ ...preview, text: event.target.value })} /></label>
      </PlanForm>
    </div>}
    {versions.data ? <DraftVersions versions={versions.data} /> : <ReadState error={versions.error} retry={versions.refresh} />}
  </Section>;
}

function ProjectDetails({ identifier, changed }: { identifier: number; changed: () => void }) {
  const path = `/projects/${identifier}`;
  const { data, error, refresh } = useDevelopment<Project>(path);
  if (!data) return <ReadState error={error} retry={refresh} />;
  return <div className="plan-stack">
    <Section title={data.title} icon={<FolderKanban size={18} />}>
      <p className="development-subtitle">{data.objective}</p>
      <small className="plan-source">Jarvis · {localAge(data.updated)}</small>
      <details className="plan-expand">
        <summary>Edit project plan</summary>
        <PlanForm key={data.revision} submit="Save project plan" save={async (values) => {
          await develop(path, {
            revision: data.revision,
            project: { title: text(values, "title"), category: text(values, "category"), objective: text(values, "objective") },
          });
          refresh();
          changed();
        }}>
          <label>Project name<input name="title" defaultValue={data.title} maxLength={240} required /></label>
          <LabCategorySelect value={data.category} />
          <label>Project objective<textarea name="objective" rows={3} defaultValue={data.objective} maxLength={4000} required /></label>
        </PlanForm>
      </details>
    </Section>
    <Section title="Milestones" icon={<ClipboardList size={18} />}>
      {!!data.milestones.length && <ul className="plan-list">{data.milestones.map((item) => <li key={item.id}>
        <div className="plan-row"><strong>{item.title}</strong><span className="plan-meta">{item.done ? "Completed" : item.due_on ? day(item.due_on) : "Open"}</span></div>
        <ActionButton label={item.done ? "Reopen milestone" : "Complete milestone"} action={async () => {
          await develop(path + `/milestones/${item.id}`, { done: !item.done });
          refresh();
        }} />
      </li>)}</ul>}
      <PlanForm submit="Add milestone" reset save={async (values) => {
        await develop(path + "/milestones", { title: text(values, "title"), due_on: optional(values, "due_on") });
        refresh();
      }}>
        <div className="form-row">
          <label>Milestone name<input name="title" maxLength={240} required /></label>
          <label>Target date<input name="due_on" type="date" /></label>
        </div>
      </PlanForm>
    </Section>
    <Section title="Build log" icon={<BookOpen size={18} />}>
      {!!data.log.length && <ul className="plan-list">{data.log.map((entry) => <li key={entry.id}>
        <strong>{entry.title}</strong><p>{entry.details}</p><small className="plan-source">Jarvis · {localAge(entry.added)}</small>
      </li>)}</ul>}
      <PlanForm submit="Save log entry" reset save={async (values) => {
        await develop(path + "/log", { title: text(values, "title"), details: text(values, "details") });
        refresh();
      }}>
        <label>Log title<input name="title" maxLength={240} required /></label>
        <label>Build notes<textarea name="details" rows={3} maxLength={4000} required /></label>
      </PlanForm>
    </Section>
    <LabDrafts project={data} />
  </div>;
}

function ImportProject({ created }: { created: (id: number) => void }) {
  const { data, error, refresh } = useDevelopment<LearningSource[]>("/learning-sources");
  const [selection, select] = useState("");
  const item = data?.find((source) => source.id === selection);
  return <Section title="Project from an imported note" icon={<BookOpen size={18} />}>
    {data ? data.length ? <PlanForm submit="Create project from note" save={async (values) => {
      if (!item) return;
      const project = await develop<{ id: number }>("/projects/import", {
        id: item.id, kind: item.kind, category: text(values, "category") as LabCategory,
      });
      created(project.id);
    }}>
      <label>Project note<select required value={selection} onChange={(event) => select(event.target.value)}>
        <option value="">Choose a record</option>
        {data.map((source) => <option key={source.id} value={source.id} disabled={!available(source.source)}>{source.title}</option>)}
      </select></label>
      {item && <><p className="plan-meta">{item.text.slice(0, 240)}</p><SourceLine source={item.source} /></>}
      <LabCategorySelect />
    </PlanForm> : <p className="plan-empty">Import a note or document with the Muse Bridge to use it as a project plan.</p>
      : <ReadState error={error} retry={refresh} />}
  </Section>;
}

function HomeLab() {
  const { data, error, refresh } = useDevelopment<ProjectItem[]>("/projects");
  const [selected, select] = useState<number | null>(null);
  const created = (value: number) => { select(value); refresh(); };
  return <div className="goal-layout development-layout">
    <div className="plan-stack">
      <Section title="Home lab projects" icon={<FolderKanban size={18} />}>
        <button className="button secondary" type="button" onClick={() => select(null)}>New lab project</button>
        {data ? data.length ? <ul className="plan-list">{data.map((item) => <li key={item.id}>
          <button type="button" className="development-choice" onClick={() => select(item.id)} aria-pressed={selected === item.id}>
            <strong>{item.title}</strong><span>{labCategories[item.category]}</span>
          </button>
        </li>)}</ul> : <p className="plan-empty development-subtitle">Add a project to plan milestones and record your results.</p>
          : <ReadState error={error} retry={refresh} />}
      </Section>
      <ImportProject created={created} />
    </div>
    {selected !== null ? <ProjectDetails key={selected} identifier={selected} changed={refresh} /> : <Section title="Plan a lab project" icon={<CodeXml size={18} />}>
      <PlanForm submit="Add project" save={async (values) => {
        const project = await develop<{ id: number }>("/projects", {
          title: text(values, "title"), category: text(values, "category"), objective: text(values, "objective"),
        });
        created(project.id);
      }}>
        <label>Project name<input name="title" maxLength={240} required /></label>
        <LabCategorySelect />
        <label>Project objective<textarea name="objective" rows={5} required maxLength={4000} /></label>
      </PlanForm>
    </Section>}
  </div>;
}

function GenerateCards({ plan, changed }: { plan: Certification; changed: () => void }) {
  const sources = useDevelopment<LearningSource[]>("/learning-sources");
  const [selection, select] = useState("");
  const item = sources.data?.find((source) => source.id === selection);
  const [preview, setPreview] = useState<{ cards: CardDraft[]; source: { kind: string; id: string } | null } | null>(null);
  return <Section title="Make flashcards" icon={<FilePenLine size={18} />}>
    <PlanForm submit="Generate flashcards" success="Cards ready" save={async (values) => {
      const source = item ? { kind: item.kind, id: item.id } : null;
      const cards = await develop<CardDraft[]>("/study/preview", source ? { source } : { text: text(values, "notes") });
      setPreview({ cards, source });
    }}>
      <label>Study source<select value={selection} onChange={(event) => select(event.target.value)}>
        <option value="">Paste my notes</option>
        {sources.data?.map((record) => <option key={record.id} value={record.id} disabled={!available(record.source)}>{record.title}</option>)}
      </select></label>
      {item ? <><p className="plan-meta">{item.text.slice(0, 260)}</p><SourceLine source={item.source} /></>
        : <label>Study notes<textarea name="notes" rows={4} required maxLength={16000} placeholder="One term and definition per line works well" /></label>}
    </PlanForm>
    {preview && <div className="plan-editor development-subtitle">
      <PlanForm submit="Save flashcards" save={async () => {
        await develop(`/study/${plan.id}/cards`, preview);
        setPreview(null);
        changed();
      }}>
        {preview.cards.map((card, index) => <div className="study-preview-row" key={index}>
          <label>Question {index + 1}<input value={card.prompt} maxLength={240} required
            onChange={(event) => setPreview({ ...preview, cards: preview.cards.map((item, i) =>
              i === index ? { ...item, prompt: event.target.value } : item) })} /></label>
          <label>Answer {index + 1}<textarea value={card.answer} maxLength={1400} rows={2} required
            onChange={(event) => setPreview({ ...preview, cards: preview.cards.map((item, i) =>
              i === index ? { ...item, answer: event.target.value } : item) })} /></label>
        </div>)}
      </PlanForm>
    </div>}
  </Section>;
}

function Flashcard({ card, plan, changed }: { card: Card; plan: Certification; changed: () => void }) {
  const [revealed, reveal] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function grade(rating: string) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await develop(`/study/${plan.id}/cards/${card.id}`, { rating, revision: card.revision });
      changed();
    } catch (failure) {
      setError(failureText(failure));
      setBusy(false);
    }
  }
  return <div className="study-card">
    <strong>{card.prompt}</strong>
    {card.source_name && card.source_at && <small className="plan-source">{card.source_name} · {localAge(card.source_at)}</small>}
    {revealed ? <>
      <p>{card.answer}</p>
      <div className="plan-controls">{["again", "hard", "good", "easy"].map((rating) => <button type="button" key={rating}
        className="button secondary study-rating" disabled={busy} onClick={() => void grade(rating)}>{rating}</button>)}</div>
    </> : <button type="button" className="button secondary" onClick={() => reveal(true)}>Reveal answer</button>}
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}

function QuizRun({ plan }: { plan: Certification }) {
  const path = `/study/${plan.id}/quiz`;
  const { data, error, refresh } = useDevelopment<Quiz[]>(path);
  const [index, setIndex] = useState(0);
  const [answer, setAnswer] = useState<{ correct: boolean; answer: string } | null>(null);
  const [correct, setCorrect] = useState(0);
  const item = data?.[index];
  if (!data) return <ReadState error={error} retry={refresh} />;
  if (!data.length) return <p className="plan-empty">Save at least two cards with different answers to make a quiz.</p>;
  if (!item) return <div className="plan-stack" role="status">
    <strong>{correct} of {data.length} answers correct</strong>
    <button type="button" className="button secondary" onClick={() => { setIndex(0); setAnswer(null); setCorrect(0); }}>Restart practice</button>
  </div>;
  return <div className="study-card">
    <p className="plan-meta">Question {index + 1} of {data.length}</p>
    <strong>{item.prompt}</strong>
    {answer ? <>
      <p role="status">{answer.correct ? "Correct." : `Answer · ${answer.answer}`}</p>
      <button className="button secondary" type="button" onClick={() => { setIndex(index + 1); setAnswer(null); }}>Next question</button>
    </> : <PlanForm submit="Check answer" success="" save={async (values) => {
      const result = await develop<{ correct: boolean; answer: string }>(path, {
        card_id: item.card_id, choice: text(values, "choice"),
      });
      if (result.correct) setCorrect((value) => value + 1);
      setAnswer(result);
    }}>
      {item.choices.map((choice) => <label key={choice} className="check-field">
        <input type="radio" name="choice" value={choice} required /> {choice}
      </label>)}
    </PlanForm>}
  </div>;
}

function Learn({ plan, changed }: { plan: Certification; changed: () => void }) {
  const cards = useDevelopment<Card[]>(`/study/${plan.id}/cards`, plan.due);
  const [quiz, setQuiz] = useState(false);
  const refresh = () => { cards.refresh(); changed(); };
  const first = cards.data?.[0];
  return <div className="plan-stack">
    <Section title={plan.title} icon={<GraduationCap size={18} />}>
      <p className="plan-meta development-subtitle">{plan.due} due · {plan.total} cards{plan.target_on && ` · Target ${day(plan.target_on)}`}</p>
      {plan.notes && <p className="plan-meta development-subtitle">{plan.notes}</p>}
      {cards.data ? first ? <Flashcard card={first} plan={plan} changed={refresh} key={first.id + "-" + first.revision} />
        : <p className="plan-empty">No cards are due for review.</p> : <ReadState error={cards.error} retry={cards.refresh} />}
      <button type="button" className="button secondary development-subtitle" onClick={() => setQuiz(!quiz)}>
        {quiz ? "Close quiz" : "Practice quiz"}
      </button>
      {quiz && <QuizRun plan={plan} />}
    </Section>
    <GenerateCards plan={plan} changed={refresh} />
  </div>;
}

function StudyPlanner() {
  const { data, error, refresh } = useDevelopment<StudyBoard>("/study");
  const [selected, select] = useState<number | null>(null);
  const plan = data?.plans.find((item) => item.id === selected) ?? data?.plans[0];
  const form = <PlanForm submit="Save study plan" reset save={async (values) => {
    const item = await develop<{ id: number }>("/study", {
      title: text(values, "title"), target_on: optional(values, "target_on"), notes: optional(values, "notes"),
    });
    select(item.id);
    refresh();
  }}>
    <label>Certification or study goal<input name="title" required maxLength={240} /></label>
    <label>Target date<input name="target_on" type="date" /></label>
    <label>Study plan notes<textarea name="notes" rows={2} maxLength={4000} /></label>
  </PlanForm>;
  return <div className="goal-layout development-layout">
    <div className="plan-stack">
      <Section title="Certification plans" icon={<GraduationCap size={18} />}>
        {data ? <ul className="plan-list">{data.plans.map((item) => <li key={item.id}>
          <button type="button" className="development-choice" aria-pressed={plan?.id === item.id} onClick={() => select(item.id)}>
            <strong>{item.title}</strong><span>{item.due} due</span>
          </button>
        </li>)}</ul> : <ReadState error={error} retry={refresh} />}
        {plan ? <details className="plan-expand"><summary>Add or update a study plan</summary>{form}</details> : form}
      </Section>
      {!!data?.assignments.length && <Section title="Related coursework" icon={<BookOpen size={18} />}>
        <ul className="plan-list">{data.assignments.map((item) => <li key={item.id}>
          <strong>{item.payload.title}</strong><p>{item.payload.course}</p>
          {item.payload.due_at && <p className="plan-meta">Due {instant(item.payload.due_at)}</p>}
          <SourceLine source={item.source} />
        </li>)}</ul>
      </Section>}
    </div>
    {plan && <Learn key={plan.id} plan={plan} changed={refresh} />}
  </div>;
}

export function SkillsPanel() {
  const [tab, setTab] = useState<"skills" | "home lab" | "study">("skills");
  return <div className="plan-stack">
    <nav className="plan-tabs" aria-label="Skills tools">
      {(["skills", "home lab", "study"] as const).map((item) => <button key={item} type="button"
        aria-pressed={tab === item} onClick={() => setTab(item)}>{item}</button>)}
    </nav>
    {tab === "skills" && <Tracker />}
    {tab === "home lab" && <HomeLab />}
    {tab === "study" && <StudyPlanner />}
  </div>;
}
