import { useState } from "react";
import { optional } from "./developmentData";
import { DraftForm } from "./LabForm";
import { type Idea, type IncomeOverview, type IncomeProject, type RankedProject, type Scores, rubricFields } from "./labData";
import { text } from "./planning";

export const stages: Record<string, string> = {
  idea: "Idea", testing: "Testing", active: "Active", paused: "Paused", closed: "Closed",
};

export function ProjectForm({ record, defaults, rubric, saved }: {
  record?: RankedProject;
  defaults?: Idea;
  rubric: IncomeOverview["rubric"];
  saved: (id: string) => void;
}) {
  const value = record?.value;
  const [scored, setScored] = useState(!!value?.scores);
  const [currency, setCurrency] = useState(value?.currency ?? "USD");
  function fields(data: FormData): IncomeProject {
    return {
      title: text(data, "title"), summary: text(data, "summary"), stage: text(data, "stage"),
      currency, reserve: optional(data, "reserve"), ledger_label: optional(data, "ledger_label"),
      scores: scored ? Object.fromEntries(
        Object.keys(rubricFields).map((key) => [key, Number(text(data, key))]),
      ) as Scores : null,
    };
  }
  return <DraftForm path="/income/projects" record={record} submit={record ? "Save project changes" : "Save income project"}
    fields={fields} saved={saved}>
    <label>Project name<input name="title" required maxLength={240} defaultValue={value?.title ?? defaults?.title} /></label>
    <label>Idea and target customer<textarea name="summary" required maxLength={4000} rows={3}
      defaultValue={value?.summary ?? defaults?.summary} /></label>
    <div className="form-row">
      <label>Stage<select name="stage" defaultValue={value?.stage ?? "idea"}>
        {Object.entries(stages).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select></label>
      <label>Project currency<input value={currency} onChange={(event) => setCurrency(event.target.value.toUpperCase())}
        readOnly={!!record} required pattern="[A-Z]{3}" maxLength={3} /></label>
    </div>
    <div className="form-row">
      <label>Cash reserve<input name="reserve" type="number" min="0" step="any" defaultValue={value?.reserve ?? ""} /></label>
      <label>Muse ledger label<input name="ledger_label" maxLength={240} defaultValue={value?.ledger_label ?? ""}
        placeholder="Uses the project name" /></label>
    </div>
    <label className="check-field"><input type="checkbox" checked={scored} onChange={(event) => setScored(event.target.checked)} /> Score this idea</label>
    {scored && <>
      <p className="plan-meta">Rate each factor from 1 (weakest) to 5 (strongest). Faster, cheaper, and lower-risk ideas score higher.</p>
      <div className="lab-ratings">
        {Object.entries(rubricFields).map(([key, label]) => <label key={key}>{label} · {rubric[key]}%
          <select name={key} defaultValue={value?.scores?.[key as keyof Scores] ?? 3}>
            {[1, 2, 3, 4, 5].map((rating) => <option key={rating}>{rating}</option>)}
          </select>
        </label>)}
      </div>
    </>}
  </DraftForm>;
}
