import { FileUp, ListChecks } from "lucide-react";
import { useState } from "react";
import { PlanForm, Section } from "./Briefing";
import { optional } from "./developmentData";
import { type ImportPreview, type RecordKind, type Upload, finance, money, recordKinds } from "./moneyData";
import { instant, text } from "./planning";

function fileFormat(file: File | null): "csv" | "ofx" {
  return /\.(ofx|qfx)$/i.test(file?.name ?? "") ? "ofx" : "csv";
}

async function decode(file: File) {
  const bytes = await file.arrayBuffer();
  try { return new TextDecoder("utf-8", { fatal: true }).decode(bytes); }
  catch { return new TextDecoder("windows-1252").decode(bytes); }
}

export function MoneyImport({ currency, refresh }: { currency: string; refresh: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [kind, setKind] = useState<RecordKind>("transaction");
  const [prepared, setPrepared] = useState<{ upload: Upload; preview: ImportPreview } | null>(null);
  const [message, setMessage] = useState("");
  const [fileError, setFileError] = useState("");
  const format = fileFormat(file);
  const singular = { transaction: "transaction", account_balance: "balance", holding: "holding", price_quote: "quote" };
  return <div className="goal-layout money-layout">
    <Section title="Import a statement" icon={<FileUp size={18} />}>
      <p className="plan-empty money-intro">Choose a file you exported. Review its records before saving them to the encrypted store.</p>
      <div onChange={() => { setPrepared(null); setMessage(""); }}>
        <PlanForm submit="Preview statement" success="Preview ready" save={async (values) => {
          if (!file || file.size > 1_500_000) return;
          const upload: Upload = {
            format, record_type: format === "ofx" ? "transaction" : kind,
            content: await decode(file), account_label: optional(values, "account"),
            currency: text(values, "currency").toUpperCase(), as_of: optional(values, "as_of"),
          };
          setPrepared({ upload, preview: await finance<ImportPreview>("/import/preview", upload) });
        }}>
          <label>Statement file<input type="file" accept=".csv,.ofx,.qfx" required onChange={(event) => {
            const next = event.target.files?.[0] ?? null;
            setFileError(next && next.size > 1_500_000 ? "Choose a statement smaller than 1.5 MB." : "");
            event.target.setCustomValidity(next && next.size > 1_500_000 ? "Choose a smaller statement file." : "");
            setFile(next);
          }} /></label>
          {fileError && <p className="error" role="alert">{fileError}</p>}
          {format === "csv" && <label>CSV records<select value={kind} onChange={(event) => setKind(event.target.value as RecordKind)}>
            {Object.entries(recordKinds).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select></label>}
          {(format === "ofx" || kind !== "price_quote") && <label>Account nickname<input name="account" maxLength={240}
            required={format === "ofx"} placeholder="e.g. Checking" /></label>}
          <div className="form-row">
            <label>Default currency<input name="currency" maxLength={3} pattern="[A-Za-z]{3}" defaultValue={currency} required /></label>
            {format === "csv" && kind !== "transaction" && <label>Statement date<input name="as_of" type="date" /></label>}
          </div>
        </PlanForm>
      </div>
      {message && <p className="saved" role="status">{message}</p>}
    </Section>
    <Section title="Review statement" icon={<ListChecks size={18} />}>
      {prepared ? <>
        <p className="plan-meta">{Object.entries(prepared.preview.counts).map(([key, count]) =>
          `${count} ${count === 1 ? singular[key as RecordKind] : recordKinds[key as RecordKind].toLowerCase()}`).join(" · ")}</p>
        <ul className="plan-list">{prepared.preview.samples.map((row, index) => {
          const item = row.payload;
          return <li key={index}>
            <div className="plan-row"><strong>{item.description || item.symbol || item.account_label}</strong>
              <span>{item.quantity && !item.value ? `${item.quantity} units` : money(item.amount ?? item.balance ?? item.value ?? item.price, item.currency)}</span></div>
            <p className="plan-meta">{recordKinds[row.type]} · {instant(row.observed_at)}</p>
          </li>;
        })}</ul>
        <PlanForm submit="Import reviewed statement" save={async () => {
          const receipt = await finance<{ accepted: number; duplicate: number; older: number }>("/import/save", {
            ...prepared.upload, approval: prepared.preview.approval,
          });
          setPrepared(null);
          setMessage(`Imported ${receipt.accepted} · Already saved ${receipt.duplicate} · Older ${receipt.older}`);
          refresh();
        }}><p className="plan-meta">Showing a sample of the records ready to import.</p></PlanForm>
      </> : <p className="plan-empty">Preview a CSV or OFX file to check its records.</p>}
    </Section>
  </div>;
}
