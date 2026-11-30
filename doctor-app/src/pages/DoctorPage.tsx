import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { addDays, formatDay, langLabel } from "../lang";
import { useAsync } from "../useAsync";

const DAYS = ["Today", "Tomorrow", "Day after"];

export default function DoctorPage() {
  const doctorId = Number(useParams().doctorId);
  const navigate = useNavigate();
  const { doctor: me, token, openLogin } = useAuth();
  const [offset, setOffset] = useState(0);
  // "Today" comes from the server (clinic time zone), so the tabs never drift with the tablet's clock.
  const [today, setToday] = useState<string | null>(null);

  const profile = useAsync(() => api.doctor(doctorId), [doctorId]);
  const date = offset === 0 || !today ? undefined : addDays(today, offset);
  const list = useAsync(() => api.dayList(doctorId, date), [doctorId, date, token]);

  useEffect(() => {
    if (list.data && offset === 0) setToday(list.data.date);
  }, [list.data, offset]);

  const p = profile.data;
  const canOpen = list.data?.can_open ?? false;

  return (
    <main className="page">
      <header className="title-row">
        <button className="back-btn" aria-label="Back" onClick={() => navigate("/")}>
          ←
        </button>
        <h1>{p?.name ?? "Doctor"}</h1>
        <button className="refresh" onClick={list.reload}>
          Refresh
        </button>
      </header>

      {profile.error && <div className="error" role="alert">{profile.error}</div>}
      {p && (
        <section className="panel profile" aria-label="Profile">
          <dl className="facts">
            <dt>Specialty</dt>
            <dd>{p.department}</dd>
            <dt>Languages</dt>
            <dd>
              {p.languages.length > 0 ? (
                <>
                  {p.languages.join(", ")} <span className="muted">· interpreter: {langLabel(p.language)}</span>
                </>
              ) : (
                langLabel(p.language)
              )}
            </dd>
            <dt>Email</dt>
            <dd>{p.email ? <a href={`mailto:${p.email}`}>{p.email}</a> : "—"}</dd>
            <dt>Mobile</dt>
            <dd>{p.mobile ?? "—"}</dd>
          </dl>
        </section>
      )}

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

      {list.data && !canOpen && list.data.appointments.length > 0 && (
        <div className="notice">
          {me ? (
            <span>
              You are logged in as {me.name}. Only {p?.name ?? "this doctor"} can open these appointments.
            </span>
          ) : (
            <>
              <span>Log in as {p?.name ?? "this doctor"} to open appointments.</span>
              <button className="primary" onClick={openLogin}>
                Provider Login
              </button>
            </>
          )}
        </div>
      )}

      {list.loading && <p className="muted">Loading…</p>}
      {list.error && (
        <div className="error" role="alert">
          {list.error} <button onClick={list.reload}>Try again</button>
        </div>
      )}
      {list.data && !list.loading && list.data.appointments.length === 0 && (
        <p className="empty">No patients booked for this day.</p>
      )}

      <ul className="rows">
        {list.data?.appointments.map((a) => (
          <li key={a.id}>
            <button className="row" disabled={!canOpen} onClick={() => navigate(`/appointment/${a.id}`)}>
              <span className="token" aria-label={`Token ${a.token}`}>
                {a.token}
              </span>
              <span className="row-main">
                <span className="row-title">
                  {a.patient.name ?? "Unnamed"}
                  {a.patient.age != null && <span className="muted">, {a.patient.age} y</span>}
                  <span className="chip">{langLabel(a.patient.language)}</span>
                </span>
                {canOpen && <span className="row-text">{a.complaint_en ?? a.complaint_original}</span>}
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
