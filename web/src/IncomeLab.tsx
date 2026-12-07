import { ArrowLeft, ArrowRight, Coins, FlaskConical, Lightbulb, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { ReadState, Section, SourceLine } from "./Briefing";
import { IncomeProjectPanel } from "./IncomeProject";
import { ProjectForm, stages } from "./IncomeProjectForm";
import { type Idea, type IncomeOverview, useLab } from "./labData";

const starterIdeas: Idea[] = [
  { title: "Small business risk review", summary: "Offer a short interview and a written risk register. Start with controls the owner explicitly authorizes you to review." },
  { title: "Security awareness workshop", summary: "Run a brief workshop on account safety and incident reporting. Test interest with a sample outline and one conversation." },
  { title: "Risk register templates", summary: "Create a simple risk register and a worked example with synthetic data. Ask one prospective user to try it." },
  { title: "Cybersecurity newsletter", summary: "Write one plain-language issue about defensive practices. Ask a few readers whether it helped them make a decision." },
  { title: "Security fundamentals tutoring", summary: "Offer one practice session on risk concepts. Use original examples and check the school's academic integrity rules." },
];

function Guideline() {
  return <Section title="Before taking on paid work" icon={<ShieldCheck size={18} />}>
    <ul className="lab-checks">
      <li>Agree on written permission, scope, and data handling before touching client systems.</li>
      <li>Record revenue and expenses, and verify the tax and registration rules that apply to you.</li>
      <li>Check contract terms and liability before promising results or accepting access.</li>
    </ul>
    <a className="lab-reference" href="https://www.irs.gov/businesses/small-businesses-self-employed/self-employed-individuals-tax-center"
      target="_blank" rel="noopener noreferrer">IRS self-employment information</a>
  </Section>;
}

export function IncomeLab() {
  const { data, error, refresh } = useLab<IncomeOverview>("/income");
  const [selected, select] = useState("");
  const [starter, setStarter] = useState<Idea>();
  if (!data) return <ReadState error={error} retry={refresh} />;
  if (selected) return <>
    <button className="button secondary lab-back" type="button" onClick={() => { select(""); refresh(); }}><ArrowLeft size={16} /> Idea pipeline</button>
    <IncomeProjectPanel identifier={selected} rubric={data.rubric} />
  </>;
  return <>
    {error && <p className="error" role="alert">{error}</p>}
    <div className="goal-layout lab-layout">
      <div className="plan-stack">
        <Section title="Idea pipeline" icon={<Lightbulb size={18} />}>
          {data.projects.length ? <ul className="plan-list lab-ideas">
            {data.projects.map((item) => <li key={item.id}>
              <button type="button" className="lab-project-link" onClick={() => select(item.id)}>
                <span className="lab-score">{item.score ?? "–"}<small>{item.score === null ? "Unscored" : "/ 100"}</small></span>
                <span><strong>{item.value.title}</strong><small>{stages[item.value.stage]} · {item.value.currency}</small></span>
                <ArrowRight size={17} aria-hidden="true" />
              </button>
              <p>{item.value.summary}</p>
              <SourceLine source={item.source} />
            </li>)}
          </ul> : <p className="plan-empty">Capture an idea and score its fit to start your pipeline.</p>}
        </Section>
        {data.ideas.length > 0 && <Section title="Ideas from your sources" icon={<Coins size={18} />}>
          <ul className="plan-list">{data.ideas.map((item) => <li key={item.id}>
            <strong>{item.payload.title}</strong><p>{item.payload.summary}</p>
            <SourceLine source={item.source} />
            <button type="button" className="button secondary lab-mini" onClick={() => setStarter(item.payload)}
              aria-label={"Use idea " + item.payload.title}>Use idea</button>
          </li>)}</ul>
        </Section>}
        <Guideline />
      </div>
      <div className="plan-stack">
        <Section title="New income project" icon={<FlaskConical size={18} />}>
          <ProjectForm key={starter?.title ?? "empty"} defaults={starter} rubric={data.rubric} saved={(id) => {
            setStarter(undefined);
            select(id);
          }} />
        </Section>
        <Section title="Low-cost starting points" icon={<Lightbulb size={18} />}>
          <ul className="plan-list">{starterIdeas.map((idea) => <li key={idea.title}>
            <div className="plan-row"><strong>{idea.title}</strong>
              <button type="button" className="button secondary" onClick={() => setStarter(idea)}
                aria-label={"Use starter " + idea.title}>Use</button>
            </div>
            <p>{idea.summary}</p>
          </li>)}</ul>
        </Section>
      </div>
    </div>
  </>;
}
