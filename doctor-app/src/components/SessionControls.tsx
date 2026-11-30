import { langLabel, PATIENT_LANGS } from "../lang";
import type { LangCode } from "../types";

interface Props {
  doctorLang: LangCode;
  patientLang: LangCode;
  onPatientLang: (lang: LangCode) => void;
}

/** FR-C2: doctor language from the profile, patient language from the booking (overridable). */
export default function SessionControls({ doctorLang, patientLang, onPatientLang }: Props) {
  return (
    <section className="panel" aria-labelledby="session-h">
      <h2 id="session-h">Interpreter</h2>
      <div className="pair">
        <div>
          <span className="label">Doctor speaks</span>
          <strong>{langLabel(doctorLang)}</strong>
        </div>
        <span className="pair-arrow" aria-hidden>
          ⇄
        </span>
        <label>
          <span className="label">Patient speaks</span>
          <select value={patientLang} onChange={(e) => onPatientLang(e.target.value as LangCode)}>
            {PATIENT_LANGS.map((l) => (
              <option key={l} value={l}>
                {langLabel(l)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <button className="start" disabled>
        Start
      </button>
      <p className="muted">The hands-free interpreter is added in M5.</p>
    </section>
  );
}
