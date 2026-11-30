import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import EventLog from "../components/EventLog";
import PrescriptionForm from "../components/PrescriptionForm";
import SessionControls from "../components/SessionControls";
import { langLabel } from "../lang";
import type { LangCode } from "../types";
import { useAsync } from "../useAsync";

export default function AppointmentDetailPage() {
  const id = Number(useParams().appointmentId);
  const { data: a, error, loading, reload } = useAsync(() => api.appointment(id), [id]);
  const [patientLang, setPatientLang] = useState<LangCode | null>(null);

  useEffect(() => {
    if (a) setPatientLang(a.language_pair.patient);
  }, [a]);

  if (loading && !a) return <main className="page"><p className="muted">Loading…</p></main>;
  if (error || !a)
    return (
      <main className="page">
        <div className="error" role="alert">
          {error ?? "Not found"} <button onClick={reload}>Try again</button>
        </div>
        <Link to="/">Back</Link>
      </main>
    );

  return (
    <main className="page">
      <header className="page-head">
        <div>
          <Link className="back" to={`/doctor/${a.doctor.id}`}>
            ← {a.doctor.name}
          </Link>
          <h1>
            <span className="token token-lg">{a.token}</span> {a.patient.name ?? "Unnamed"}
            {a.patient.age != null && <span className="muted">, {a.patient.age} y</span>}
          </h1>
          <p className="muted">
            {a.date} · {a.time} · {a.department} · {langLabel(a.patient.language)} · phone {a.phone_masked}
          </p>
        </div>
        <div className="head-actions">
          <button onClick={reload}>Refresh</button>
        </div>
      </header>

      <section className="panel">
        <h2>Complaint</h2>
        <p className="lead">{a.complaint_en ?? "English translation not available."}</p>
        <p className="original" lang={a.patient.language}>
          {a.complaint_original}
        </p>
        <dl className="facts">
          <dt>Since</dt>
          <dd lang={a.patient.language}>{a.since_when ?? "—"}</dd>
          <dt>Current medicines</dt>
          <dd lang={a.patient.language}>{a.current_medicines ?? "—"}</dd>
        </dl>
      </section>

      {patientLang && (
        <SessionControls doctorLang={a.language_pair.doctor} patientLang={patientLang} onPatientLang={setPatientLang} />
      )}
      <PrescriptionForm />
      <EventLog events={a.events} />
    </main>
  );
}
