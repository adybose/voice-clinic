import { useState } from "react";
import type { PrescriptionItem } from "../types";

const EMPTY: PrescriptionItem = { medicine: "", dose: "", timing: "", food_relation: "", duration: "" };
const FIELDS: { key: keyof PrescriptionItem; label: string; placeholder: string }[] = [
  { key: "medicine", label: "Medicine", placeholder: "Paracetamol 500 mg" },
  { key: "dose", label: "Dose", placeholder: "1 tablet" },
  { key: "timing", label: "Timing", placeholder: "morning, night" },
  { key: "food_relation", label: "Food", placeholder: "after food" },
  { key: "duration", label: "Duration", placeholder: "5 days" },
];

/** FR-P1 form. Saving arrives with T6.1 (PUT /api/appointments/{id}/prescription). */
export default function PrescriptionForm() {
  const [items, setItems] = useState<PrescriptionItem[]>([{ ...EMPTY }]);
  const [advice, setAdvice] = useState("");
  const [followUp, setFollowUp] = useState("");

  const update = (i: number, key: keyof PrescriptionItem, value: string) =>
    setItems((rows) => rows.map((r, j) => (j === i ? { ...r, [key]: value } : r)));

  return (
    <section className="panel" aria-labelledby="rx-h">
      <h2 id="rx-h">Prescription</h2>
      {items.map((item, i) => (
        <fieldset key={i} className="rx-row">
          <legend>Medicine {i + 1}</legend>
          {FIELDS.map((f) => (
            <label key={f.key}>
              <span className="label">{f.label}</span>
              <input value={item[f.key]} placeholder={f.placeholder} onChange={(e) => update(i, f.key, e.target.value)} />
            </label>
          ))}
          {items.length > 1 && (
            <button type="button" className="link-button" onClick={() => setItems((rows) => rows.filter((_, j) => j !== i))}>
              Remove medicine {i + 1}
            </button>
          )}
        </fieldset>
      ))}
      <button type="button" onClick={() => setItems((rows) => [...rows, { ...EMPTY }])}>
        Add medicine
      </button>
      <label>
        <span className="label">Advice</span>
        <textarea value={advice} rows={2} onChange={(e) => setAdvice(e.target.value)} />
      </label>
      <label>
        <span className="label">Follow-up date</span>
        <input type="date" value={followUp} onChange={(e) => setFollowUp(e.target.value)} />
      </label>
      <button className="primary" disabled>
        Save prescription
      </button>
      <p className="muted">Saving is added in M6.</p>
    </section>
  );
}
