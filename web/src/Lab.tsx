import { FlaskConical } from "lucide-react";
import { Section } from "./Briefing";
import { IncomeLab } from "./IncomeLab";
import { Intelligence } from "./Intelligence";

export type LabTab = "income" | "intelligence";

export function Lab({ active, select, available, openSources }: {
  active: LabTab; select: (tab: LabTab) => void; available: boolean; openSources: () => void;
}) {
  if (!available) return <Section title="Set up Lab" icon={<FlaskConical size={18} />}>
    <p>Initialize the encrypted bridge store and start Jarvis with <code>JARVIS_MUSE=1</code>.</p>
    <p className="plan-meta">The local bridge store works with manual notes and records.</p>
  </Section>;
  return <div className="plan-page lab-page">
    <nav className="plan-tabs lab-tabs" aria-label="Lab workspace">
      <button type="button" aria-pressed={active === "income"} onClick={() => select("income")}>Income Lab</button>
      <button type="button" aria-pressed={active === "intelligence"} onClick={() => select("intelligence")}>Intelligence</button>
    </nav>
    {active === "income" ? <IncomeLab /> : <Intelligence openSources={openSources} />}
  </div>;
}
