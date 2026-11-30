import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api";
import { useAuth } from "../auth";
import Bilingual from "../components/Bilingual";
import EndVisit from "../components/EndVisit";
import EventLog from "../components/EventLog";
import PrescriptionForm from "../components/PrescriptionForm";
import QuestionList from "../components/QuestionList";
import SessionControls from "../components/SessionControls";
import { langLabel } from "../lang";
import type { AppointmentDetail, Doctor, DoctorQuestion, LangCode, SavedPrescription } from "../types";

type State =
  | { kind: "loading" }
  | { kind: "ok"; a: AppointmentDetail }
  | { kind: "locked"; owner: Doctor | null }
  | { kind: "error"; message: string };

export default function AppointmentDetailPage() {
  const id = Number(useParams().appointmentId);
  const navigate = useNavigate();
  const { token, ready, doctor: me, openLogin } = useAuth();
  const [state, setState] = useState<State>({ kind: "loading" });
  const [tick, setTick] = useState(0);
  const [patientLang, setPatientLang] = useState<LangCode | null>(null);
  const [rx, setRx] = useState<SavedPrescription | null>(null);
  const [questions, setQuestions] = useState<DoctorQuestion[]>([]);

  useEffect(() => {
    if (state.kind !== "ok") return;
    let live = true;
    api.questions({ appointmentId: state.a.id }).then((q) => live && setQuestions(q)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, [state]);

  useEffect(() => {
    if (!ready) return;
    let live = true;
    const locked = () =>
      api
        .appointmentOwner(id)
        .then((o) => live && setState({ kind: "locked", owner: o.doctor }))
        .catch((e: Error) => live && setState({ kind: "error", message: e.message }));
    setState({ kind: "loading" });
    if (!token) {
      locked(); // no patient data is requested without a login
    } else {
      api
        .appointment(id)
        .then(async (a) => {
          const saved = await api.prescription(id).catch(() => null);
          if (!live) return;
          setRx(saved);
          setState({ kind: "ok", a });
          setPatientLang(a.language_pair.patient);
        })
        .catch((e: ApiError) => {
          if (!live) return;
          if (e.status === 401 || e.status === 403) locked();
          else setState({ kind: "error", message: e.message });
        });
    }
    return () => {
      live = false;
    };
  }, [id, token, ready, tick]);

  if (state.kind === "loading") return <main className="page"><p className="muted">Loading…</p></main>;
  if (state.kind === "error")
    return (
      <main className="page">
        <div className="error" role="alert">
          {state.message} <button onClick={() => setTick((t) => t + 1)}>Try again</button>
        </div>
      </main>
    );
  if (state.kind === "locked") {
    const owner = state.owner;
    return (
      <main className="page">
        <header className="title-row">
          <button className="back-btn" aria-label="Back" onClick={() => navigate(owner ? `/doctor/${owner.id}` : "/")}>
            ←
          </button>
          <h1>Appointment</h1>
        </header>
        <section className="panel locked">
          <p>
            This appointment belongs to <strong>{owner?.name ?? "another doctor"}</strong>.{" "}
            {me ? `You are logged in as ${me.name}.` : `Log in as ${owner?.name ?? "the doctor"} to open it.`}
          </p>
          {!me && (
            <button className="primary" onClick={openLogin}>
              Provider Login
            </button>
          )}
        </section>
      </main>
    );
  }

  const a = state.a;
  const plang = a.patient.language;
  return (
    <main className="page">
      <header className="title-row">
        <button className="back-btn" aria-label="Back" onClick={() => navigate(`/doctor/${a.doctor.id}`)}>
          ←
        </button>
        <div className="title-block">
          <h1>
            <span className="token token-lg">{a.token}</span> {a.patient.name ?? "Unnamed"}
            {a.patient.age != null && <span className="muted">, {a.patient.age} y</span>}
          </h1>
          {a.patient.name_original && a.patient.name_original !== a.patient.name && (
            <p className="muted name-original" lang={plang}>
              {a.patient.name_original}
            </p>
          )}
          <p className="muted">
            {a.date} · {a.time} · {a.department} · {langLabel(plang)} · phone {a.phone_masked}
          </p>
        </div>
        <button className="refresh" onClick={() => setTick((t) => t + 1)}>
          Refresh
        </button>
      </header>

      <section className="panel" aria-label="Patient details">
        <dl className="facts">
          <dt>Complaint</dt>
          <dd>
            <Bilingual en={a.complaint_en} original={a.complaint_original} lang={plang} />
          </dd>
          <dt>Since</dt>
          <dd>
            <Bilingual en={a.since_when_en} original={a.since_when} lang={plang} />
          </dd>
          <dt>Current medicines</dt>
          <dd>
            <Bilingual en={a.current_medicines_en} original={a.current_medicines} lang={plang} />
          </dd>
        </dl>
      </section>

      {patientLang && (
        <SessionControls
          appointmentId={a.id}
          doctorLang={a.language_pair.doctor}
          patientLang={patientLang}
          onPatientLang={setPatientLang}
          patientGender={a.patient.gender ?? null}
          doctorGender={a.doctor.gender ?? null}
          canExplain={rx !== null}
          ended={rx?.status === "final"}
        />
      )}
      <PrescriptionForm appointmentId={a.id} saved={rx} onSaved={setRx} />
      <EndVisit appointmentId={a.id} rx={rx} patientLang={plang} onChange={setRx} />
      {questions.length > 0 && (
        <section className="panel" aria-labelledby="questions-h">
          <h2 id="questions-h">Questions after the visit</h2>
          <QuestionList questions={questions} showPatient={false}
            onChanged={(q) => setQuestions((list) => list.map((x) => (x.id === q.id ? q : x)))} />
        </section>
      )}
      <EventLog events={a.events} />
    </main>
  );
}
