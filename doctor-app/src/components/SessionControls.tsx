import { useEffect, useRef, useState } from "react";
import type { InterpreterClient, InterpreterFactory } from "../interpreter";
import { langLabel, PATIENT_LANGS } from "../lang";
import type { Gender, InterpreterStatus, InterpreterTurn, LangCode, SessionKind } from "../types";
import Transcript, { otherLanguage } from "./Transcript";
import VoiceToggle from "./VoiceToggle";

const STATUS_TEXT: Record<InterpreterStatus, string> = {
  idle: "Ready. Tap Start, then speak first.",
  connecting: "Connecting…",
  listening_doctor: "Listening to doctor…",
  listening_patient: "Listening to patient…",
  translating: "Translating…",
  speaking_to_patient: "Speaking to patient…",
  speaking_to_doctor: "Speaking to doctor…",
};

/** Loads the Pipecat client only when a session starts, keeping it out of the main bundle. */
const lazyInterpreter: InterpreterFactory = (events, audio) => {
  let real: InterpreterClient | null = null;
  return {
    async start(...args) {
      const { createInterpreter } = await import("../interpreter");
      real = createInterpreter(events, audio);
      return real.start(...args);
    },
    stop: async () => (real ? real.stop() : []),
  };
};

interface Props {
  appointmentId: number;
  doctorLang: LangCode;
  patientLang: LangCode;
  onPatientLang: (lang: LangCode) => void;
  patientGender?: Gender | null;
  doctorGender?: Gender | null;
  /** A saved prescription exists, so it can be explained (FR-P2). */
  canExplain?: boolean;
  /** The visit has ended: no more sessions. */
  ended?: boolean;
  kind?: SessionKind;
  factory?: InterpreterFactory;
}

/** FR-C2..C7: one Start/Stop button for the hands-free interpreter, a status line and a live transcript. */
export default function SessionControls({
  appointmentId, doctorLang, patientLang, onPatientLang, patientGender = null, doctorGender = null,
  kind: initialKind = "consultation", canExplain = false, ended = false, factory = lazyInterpreter,
}: Props) {
  const [kind, setKind] = useState<SessionKind>(initialKind);
  const [past, setPast] = useState<{ kind: SessionKind; turns: InterpreterTurn[] }[]>([]);
  const [sessionKind, setSessionKind] = useState<SessionKind>(initialKind);
  const [gender, setGender] = useState<Gender | null>(patientGender);
  const [docGender, setDocGender] = useState<Gender | null>(doctorGender);
  const audio = useRef<HTMLAudioElement>(null);
  const client = useRef<InterpreterClient | null>(null);
  const [status, setStatus] = useState<InterpreterStatus>("idle");
  const [running, setRunning] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [turns, setTurns] = useState<InterpreterTurn[]>([]);

  useEffect(() => () => void client.current?.stop().catch(() => undefined), []);

  const start = async () => {
    setError(null);
    if (turns.length > 0) setPast((p) => [...p, { kind: sessionKind, turns }]);
    setTurns([]);
    setSessionKind(kind);
    setBusy(true);
    const c = factory(
      {
        onStatus: setStatus,
        // The translation shows when its audio starts (turn_timing), so text and voice arrive together.
        onTurn: (t) =>
          setTurns((list) => [
            ...list.filter((x) => x.id !== t.id),
            { ...t, pending: Boolean(t.translated_text) && !t.skipped && t.relayed !== false },
          ]),
        onTiming: (id, tts, total) =>
          setTurns((list) =>
            list.map((t) => (t.id === id ? { ...t, tts_first_audio_ms: tts, total_ms: total, pending: false } : t)),
          ),
        onTurnRemoved: (id) => setTurns((list) => list.filter((t) => t.id !== id)),
        onError: setError,
        onEnded: () => {
          setRunning(false);
          setStatus("idle");
        },
      },
      audio.current!,
    );
    client.current = c;
    try {
      await c.start(appointmentId, kind, patientLang, gender, docGender);
      setRunning(true);
      setStatus((s) => (s === "connecting" || s === "idle" ? "listening_doctor" : s));
    } catch (e) {
      client.current = null;
      setStatus("idle");
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const stop = async () => {
    setBusy(true);
    try {
      const saved = await client.current?.stop();
      if (saved && saved.length > 0) setTurns(saved); // stored turns carry final timings
    } catch (e) {
      setError((e as Error).message);
    } finally {
      client.current = null;
      setRunning(false);
      setStatus("idle");
      setBusy(false);
    }
  };

  return (
    <section className="panel" aria-labelledby="session-h">
      <h2 id="session-h">Interpreter</h2>
      <div className="pair">
        <div className="pair-side">
          <div className="field">
            <span className="label" id="doctor-speaks">Doctor speaks</span>
            <span className="readonly-box" aria-labelledby="doctor-speaks">{langLabel(doctorLang)}</span>
          </div>
          <VoiceToggle label="Doctor voice" value={docGender} onChange={setDocGender} disabled={running || busy} />
        </div>
        <span className="pair-arrow" aria-hidden>
          ⇄
        </span>
        <div className="pair-side">
          <label className="field">
            <span className="label">Patient speaks</span>
            <select value={patientLang} disabled={running || busy} onChange={(e) => onPatientLang(e.target.value as LangCode)}>
              {PATIENT_LANGS.map((l) => (
                <option key={l} value={l}>
                  {langLabel(l)}
                </option>
              ))}
            </select>
          </label>
          <VoiceToggle label="Patient voice" value={gender} onChange={setGender} disabled={running || busy} />
        </div>
      </div>
      <div className="segmented kind-pick" role="group" aria-label="Session">
        {(
          [
            ["consultation", "Consultation"],
            ["prescription", "Explain prescription"],
          ] as [SessionKind, string][]
        ).map(([k, label]) => (
          <button
            key={k}
            type="button"
            className={kind === k ? "seg seg-on" : "seg"}
            aria-pressed={kind === k}
            disabled={running || busy || ended || (k === "prescription" && !canExplain)}
            title={k === "prescription" && !canExplain ? "Save the prescription first" : undefined}
            onClick={() => setKind(k)}
          >
            {label}
          </button>
        ))}
      </div>
      <button
        className={running ? "start stop" : "start"}
        disabled={busy || (ended && !running)}
        onClick={running ? stop : start}
      >
        {busy ? (running ? "Stopping…" : "Starting…") : running ? "Stop" : "Start"}
      </button>
      <p className={`status status-${status}`} role="status" aria-live="polite">
        {STATUS_TEXT[status]}
      </p>
      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
      {(() => {
        const lastTwo = turns.filter((t) => t.role === "patient" && !t.skipped).slice(-2);
        const spoke = lastTwo.length === 2 ? lastTwo.map((t) => (t.lang_guessed ? null : otherLanguage(t, patientLang))) : [];
        return spoke.length === 2 && spoke[0] && spoke[0] === spoke[1] ? (
          <p className="notice" role="note">
            The patient seems to be speaking {spoke[0]}. Stop and switch “Patient speaks” to {spoke[0]} if needed.
          </p>
        ) : null;
      })()}
      <audio ref={audio} autoPlay playsInline />
      {past.map((p, i) => (
        <details key={i} className="past-session">
          <summary>
            {p.kind === "prescription" ? "Prescription explanation" : "Consultation"} · {p.turns.length} turns
          </summary>
          <Transcript turns={p.turns} patientLang={patientLang} />
        </details>
      ))}
      {(turns.length > 0 || running) && past.length > 0 && (
        <h3 className="session-title">{sessionKind === "prescription" ? "Prescription explanation" : "Consultation"}</h3>
      )}
      <Transcript turns={turns} patientLang={patientLang} />
    </section>
  );
}
