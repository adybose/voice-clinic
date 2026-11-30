import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api";
import type { PrescriptionItem, SavedPrescription } from "../types";

const EMPTY: PrescriptionItem = { medicine: "", dose: "", timing: "", food_relation: "", duration: "" };
const FIELDS: { key: keyof PrescriptionItem; label: string; placeholder: string }[] = [
  { key: "medicine", label: "Medicine", placeholder: "Paracetamol 500 mg" },
  { key: "dose", label: "Dose", placeholder: "1 tablet" },
  { key: "timing", label: "Timing", placeholder: "morning, night" },
  { key: "food_relation", label: "Food", placeholder: "after food" },
  { key: "duration", label: "Duration", placeholder: "5 days" },
];

interface Props {
  appointmentId: number;
  saved: SavedPrescription | null;
  onSaved: (rx: SavedPrescription) => void;
}

/** FR-P1: the written prescription is the record. Read-only once the visit has ended. */
export default function PrescriptionForm({ appointmentId, saved, onSaved }: Props) {
  const [items, setItems] = useState<PrescriptionItem[]>(saved?.items.length ? saved.items : [{ ...EMPTY }]);
  const [advice, setAdvice] = useState(saved?.advice ?? "");
  const [followUp, setFollowUp] = useState(saved?.follow_up_date ?? "");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const locked = saved?.status === "final";

  useEffect(() => {
    if (saved && !dirty) {
      setItems(saved.items.length ? saved.items : [{ ...EMPTY }]);
      setAdvice(saved.advice);
      setFollowUp(saved.follow_up_date ?? "");
    }
  }, [saved, dirty]);

  const change = (fn: () => void) => {
    fn();
    setDirty(true);
  };
  const update = (i: number, key: keyof PrescriptionItem, value: string) =>
    change(() => setItems((rows) => rows.map((r, j) => (j === i ? { ...r, [key]: value } : r))));

  const save = async (e: FormEvent) => {
    e.preventDefault();
    const filled = items.filter((it) => Object.values(it).some((v) => v.trim()));
    if (filled.length === 0 || filled.some((it) => !it.medicine.trim())) {
      setError("Each medicine needs a name.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const rx = await api.savePrescription(appointmentId, { items: filled, advice, follow_up_date: followUp || null });
      setDirty(false);
      onSaved(rx);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel" aria-labelledby="rx-h">
      <h2 id="rx-h">Prescription</h2>
      <form onSubmit={save}>
        <fieldset className="rx-fields" disabled={locked || busy}>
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
                <button type="button" className="danger" onClick={() => change(() => setItems((rows) => rows.filter((_, j) => j !== i)))}>
                  Remove medicine {i + 1}
                </button>
              )}
            </fieldset>
          ))}
          {!locked && items.length < 10 && (
            <button type="button" onClick={() => change(() => setItems((rows) => [...rows, { ...EMPTY }]))}>
              Add medicine
            </button>
          )}
          <label>
            <span className="label">Advice</span>
            <textarea value={advice} rows={2} onChange={(e) => change(() => setAdvice(e.target.value))} />
          </label>
          <label>
            <span className="label">Follow-up date</span>
            <input type="date" value={followUp} onChange={(e) => change(() => setFollowUp(e.target.value))} />
          </label>
        </fieldset>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        {locked ? (
          <p className="muted">The visit has ended. This prescription is final.</p>
        ) : (
          <div className="form-actions">
            <button type="submit" className="primary" disabled={busy || (!dirty && saved !== null)}>
              {busy ? "Saving…" : "Save prescription"}
            </button>
            <span className="muted" role="status">
              {dirty ? "Not saved yet" : saved ? "Saved" : ""}
            </span>
          </div>
        )}
      </form>
    </section>
  );
}
