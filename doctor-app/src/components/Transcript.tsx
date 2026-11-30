import { useEffect, useRef } from "react";
import { LANG_LABEL } from "../lang";
import type { InterpreterTurn, LangCode } from "../types";

/** The patient spoke a language other than the one set for the session. */
export function otherLanguage(t: InterpreterTurn, patientLang: string): string | null {
  if (t.role !== "patient" || !t.source_lang || t.source_lang === patientLang || t.source_lang === "en-IN") return null;
  return (LANG_LABEL[t.source_lang as LangCode] ?? t.source_lang).split(" · ").pop() ?? t.source_lang;
}

const BUDGET_MS = 2500;

function Latency({ ms }: { ms: number | null | undefined }) {
  if (ms == null) return null;
  const ok = ms <= BUDGET_MS;
  return (
    <span className={ok ? "badge badge-ok" : "badge badge-slow"} title="From the end of speech to the first translated audio">
      {(ms / 1000).toFixed(1)} s
    </span>
  );
}

export default function Transcript({ turns, patientLang }: { turns: InterpreterTurn[]; patientLang: string }) {
  const end = useRef<HTMLLIElement>(null);
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "nearest" });
  }, [turns.length]);

  if (turns.length === 0) return <p className="muted">The conversation will appear here.</p>;
  return (
    <ol className="transcript" aria-label="Transcript">
      {turns.map((t) => {
        const fromPatient = t.role === "patient";
        const srcLang = t.source_lang ?? (fromPatient ? patientLang : "en-IN");
        return (
          <li
            key={t.id}
            className={`turn ${fromPatient ? "turn-patient" : "turn-doctor"}${t.skipped ? " turn-skipped" : ""}`}
          >
            <div className="turn-head">
              <strong>{fromPatient ? "Patient" : "Doctor"}</strong>
              {otherLanguage(t, patientLang) && <span className="chip">Spoke {otherLanguage(t, patientLang)}</span>}
              {t.skipped ? (
                <span className="chip chip-muted">Not translated</span>
              ) : (
                t.unsure && <span className="chip chip-warn">Asked to repeat</span>
              )}
              {!t.skipped && <Latency ms={t.total_ms} />}
            </div>
            <p className="turn-src" lang={srcLang}>
              {t.corrected_text ?? t.source_text}
            </p>
            {t.corrected_text && (
              <p className="turn-heard" lang={srcLang}>
                heard: {t.source_text}
              </p>
            )}
            {t.translated_text && !t.pending && (
              <p className="turn-dst" lang={t.target_lang ?? (fromPatient ? "en-IN" : patientLang)}>
                {t.translated_text}
              </p>
            )}
          </li>
        );
      })}
      <li ref={end} aria-hidden className="transcript-end" />
    </ol>
  );
}
