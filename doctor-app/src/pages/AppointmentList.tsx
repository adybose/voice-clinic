import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { addDays, formatDay, langLabel } from "../lang";
import { useAsync } from "../useAsync";

const DAYS = ["Today", "Tomorrow", "Day after"];

export default function AppointmentList() {
  const doctorId = Number(useParams().doctorId);
  const navigate = useNavigate();
  const [offset, setOffset] = useState(0);
  // "Today" comes from the server (clinic time zone), so the tabs never drift with the tablet's clock.
  const [today, setToday] = useState<string | null>(null);

  const date = offset === 0 || !today ? undefined : addDays(today, offset);
  const { data, error, loading, reload } = useAsync(() => api.dayList(doctorId, date), [doctorId, date]);

  useEffect(() => {
    if (data && offset === 0) setToday(data.date);
  }, [data, offset]);

  return (
    <main className="page">
      <header className="page-head">
        <div>
          <h1>{data?.doctor.name ?? "Appointments"}</h1>
          {data && (
            <p className="muted">
              {data.doctor.department} · {langLabel(data.doctor.language)}
            </p>
          )}
        </div>
        <div className="head-actions">
          <button onClick={reload}>Refresh</button>
          <Link className="button-link" to="/">
            Change doctor
          </Link>
        </div>
      </header>

      <nav className="tabs" aria-label="Day">
        {DAYS.map((label, i) => (
          <button
            key={label}
            className={i === offset ? "tab tab-on" : "tab"}
            aria-pressed={i === offset}
            disabled={i > 0 && !today}
            onClick={() => setOffset(i)}
          >
            {label}
            {today && <span className="tab-date">{formatDay(addDays(today, i))}</span>}
          </button>
        ))}
      </nav>

      {loading && <p className="muted">Loading…</p>}
      {error && (
        <div className="error" role="alert">
          {error} <button onClick={reload}>Try again</button>
        </div>
      )}
      {data && !loading && data.appointments.length === 0 && <p className="empty">No patients booked for this day.</p>}

      <ul className="rows">
        {data?.appointments.map((a) => (
          <li key={a.id}>
            <button className="row" onClick={() => navigate(`/appointment/${a.id}`)}>
              <span className="token" aria-label={`Token ${a.token}`}>
                {a.token}
              </span>
              <span className="row-main">
                <span className="row-title">
                  {a.patient.name ?? "Unnamed"}
                  {a.patient.age != null && <span className="muted">, {a.patient.age} y</span>}
                  <span className="chip">{langLabel(a.patient.language)}</span>
                </span>
                <span className="row-text">{a.complaint_en ?? a.complaint_original}</span>
              </span>
              <span className="row-time">
                {a.time}
                {a.status !== "booked" && <span className="chip chip-muted">{a.status}</span>}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </main>
  );
}
