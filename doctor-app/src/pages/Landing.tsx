import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { formatDay } from "../lang";
import { useAsync } from "../useAsync";

export default function Landing() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const dept = params.get("dept");
  const { data, error, loading, reload } = useAsync(() => api.roster(), []);
  const doctors = data?.doctors.filter((d) => !dept || d.department === dept) ?? [];

  const choose = (d: string | null) => setParams(d ? { dept: d } : {}, { replace: true });

  return (
    <main className="page">
      <section className="hero">
        <h1>Today's roster</h1>
        {data && <p className="muted">{formatDay(data.date, { weekday: "long", month: "long" })}</p>}
      </section>

      {data && (
        <div className="filters" role="group" aria-label="Department">
          <button className={!dept ? "chip-btn chip-on" : "chip-btn"} aria-pressed={!dept} onClick={() => choose(null)}>
            All
          </button>
          {data.departments.map((d) => (
            <button key={d} className={dept === d ? "chip-btn chip-on" : "chip-btn"} aria-pressed={dept === d} onClick={() => choose(d)}>
              {d}
            </button>
          ))}
        </div>
      )}

      {loading && <p className="muted">Loading roster…</p>}
      {error && (
        <div className="error" role="alert">
          {error} <button onClick={reload}>Try again</button>
        </div>
      )}
      {data && doctors.length === 0 && <p className="empty">No doctors on duty{dept ? ` in ${dept}` : ""} today.</p>}

      <ul className="cards">
        {doctors.map((d) => (
          <li key={d.id}>
            <button className="card" onClick={() => navigate(`/doctor/${d.id}`)}>
              <span className="card-title">{d.name}</span>
              <span className="card-sub">{d.department}</span>
              <span className="card-sub">{d.languages.join(", ")}</span>
              <span className="card-foot">
                <span>{d.hours}</span>
                <span className="chip">
                  {d.booked} {d.booked === 1 ? "patient" : "patients"}
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </main>
  );
}
