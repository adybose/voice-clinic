import { useEffect, useState } from "react";
import { api } from "../api";
import { langLabel } from "../lang";
import type { LangCode, SavedPrescription } from "../types";
import { item_line } from "./rxLines";

interface Props {
  appointmentId: number;
  rx: SavedPrescription | null;
  patientLang: LangCode;
  onChange: (rx: SavedPrescription) => void;
}

function useAudioUrl(url: string | null): string | null {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    if (!url) {
      setSrc(null);
      return;
    }
    let objectUrl: string | null = null;
    let live = true;
    api
      .audio(url)
      .then((blob) => {
        if (!live) return;
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
      })
      .catch(() => live && setSrc(null));
    return () => {
      live = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [url]);
  return src;
}

/** FR-P3: prepare the patient's version, let the doctor check it, then end the visit. */
export default function EndVisit({ appointmentId, rx, patientLang, onChange }: Props) {
  const [busy, setBusy] = useState<null | "preparing" | "confirming">(null);
  const [error, setError] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const audioSrc = useAudioUrl(rx?.audio_url ?? null);
  const status = rx?.status ?? null;

  const prepare = async () => {
    setBusy("preparing");
    setError(null);
    try {
      const out = await api.endVisit(appointmentId);
      setWarning(out.warning);
      onChange(out);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const confirm = async () => {
    setBusy("confirming");
    setError(null);
    try {
      onChange(await api.confirmEnd(appointmentId));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <section className="panel" aria-labelledby="end-h">
      <h2 id="end-h">{status === "final" ? "Visit ended" : "End visit"}</h2>
      {status === null && <p className="muted">Save the prescription first.</p>}
      {status === "draft" && (
        <>
          <p className="muted">
            Prepares the prescription in plain {langLabel(patientLang)} with audio, an English back-translation for you to
            check, and a short visit summary. Nothing reaches the patient until you confirm.
          </p>
          <button className="primary" onClick={prepare} disabled={busy !== null}>
            {busy === "preparing" ? "Preparing the patient's prescription…" : "End visit"}
          </button>
        </>
      )}
      {(status === "ready" || status === "final") && rx && (
        <div className="review">
          <div className="review-grid">
            <div>
              <h3>What you wrote</h3>
              <ul className="plain-list">
                {rx.items.map((it, i) => (
                  <li key={i}>{item_line(it)}</li>
                ))}
                {rx.advice && <li>Advice: {rx.advice}</li>}
                {rx.follow_up_date && <li>Follow-up: {rx.follow_up_date}</li>}
              </ul>
            </div>
            <div>
              <h3>What the patient will hear, in English</h3>
              <p className="pre">{rx.back_translation}</p>
            </div>
          </div>
          <h3>For the patient, in {langLabel(patientLang)}</h3>
          <p className="pre patient-text" lang={patientLang}>
            {rx.patient_text}
          </p>
          {audioSrc ? (
            <audio controls src={audioSrc} aria-label="Prescription audio" />
          ) : (
            rx.audio_url && <p className="muted">Loading audio…</p>
          )}
          {warning && <p className="form-error">{warning}</p>}
          <h3>Visit summary</h3>
          <p>{rx.summary_en}</p>
          <p className="muted" lang={patientLang}>
            {rx.summary_patient_lang}
          </p>
          {status === "ready" ? (
            <div className="form-actions">
              <button className="primary" onClick={confirm} disabled={busy !== null}>
                {busy === "confirming" ? "Ending…" : "Confirm and end visit"}
              </button>
              <button onClick={prepare} disabled={busy !== null}>
                {busy === "preparing" ? "Preparing…" : "Regenerate"}
              </button>
              <button
                onClick={() => document.getElementById("rx-h")?.scrollIntoView?.({ behavior: "smooth" })}
                disabled={busy !== null}
              >
                Edit prescription
              </button>
            </div>
          ) : (
            <p className="muted">The prescription is final. The patient can hear it again by calling the clinic.</p>
          )}
        </div>
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
