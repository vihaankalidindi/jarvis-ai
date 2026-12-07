import { type ReactNode, useRef } from "react";
import { PlanForm } from "./Briefing";
import { type LabRecord, lab } from "./labData";

export function DraftForm({ path, record, submit, fields, children, saved }: {
  path: string;
  record?: Pick<LabRecord<unknown>, "id" | "revision">;
  submit: string;
  fields: (values: FormData) => object;
  children: ReactNode;
  saved: (id: string) => void;
}) {
  const key = useRef(record?.id ?? "");
  return <PlanForm submit={submit} reset={!record} save={async (values) => {
    key.current ||= crypto.randomUUID();
    await lab(path, { id: key.current, revision: record?.revision ?? 0, value: fields(values) });
    const id = key.current;
    if (!record) key.current = "";
    saved(id);
  }}>{children}</PlanForm>;
}
