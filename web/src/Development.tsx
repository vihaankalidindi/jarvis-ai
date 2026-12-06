import { useState } from "react";
import { CareerPanel } from "./Career";
import { SkillsPanel } from "./Skills";

export function Development({ voice }: { voice: boolean }) {
  const [view, change] = useState<"career" | "skills">("career");
  return <div className="plan-page development-page">
    <nav className="development-nav" aria-label="Career workspace">
      <button type="button" aria-pressed={view === "career"} onClick={() => change("career")}>Career pipeline</button>
      <button type="button" aria-pressed={view === "skills"} onClick={() => change("skills")}>Skills &amp; portfolio</button>
    </nav>
    {view === "career" ? <CareerPanel voice={voice} /> : <SkillsPanel />}
  </div>;
}
