import { useEffect, useRef } from "react";
import type { InterpreterTurn } from "../types";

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
        return (
          <li key={t.id} className={fromPatient ? "turn turn-patient" : "turn turn-doctor"}>
            <div className="turn-head">
              <strong>{fromPatient ? "Patient" : "Doctor"}</strong>
              {t.unsure && <span className="chip chip-warn">Asked to repeat</span>}
              <Latency ms={t.total_ms} />
            </div>
            <p className="turn-src" lang={t.source_lang ?? (fromPatient ? patientLang : "en-IN")}>
              {t.source_text}
            </p>
            {t.translated_text && (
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
