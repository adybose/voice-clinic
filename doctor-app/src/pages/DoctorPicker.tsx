import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { langLabel, rememberDoctor, rememberedDoctor } from "../lang";
import { useAsync } from "../useAsync";

export default function DoctorPicker() {
  const navigate = useNavigate();
  const { data, error, loading, reload } = useAsync(api.doctors, []);
  const last = rememberedDoctor();

  const pick = (id: number) => {
    rememberDoctor(id);
    navigate(`/doctor/${id}`);
  };

  return (
    <main className="page">
      <header className="page-head">
        <h1>Who is seeing patients?</h1>
      </header>
      {loading && <p className="muted">Loading doctors…</p>}
      {error && (
        <div className="error" role="alert">
          {error} <button onClick={reload}>Try again</button>
        </div>
      )}
      <ul className="cards">
        {data?.map((d) => (
          <li key={d.id}>
            <button className={`card${d.id === last ? " card-last" : ""}`} onClick={() => pick(d.id)}>
              <span className="card-title">{d.name}</span>
              <span className="card-sub">
                {d.department} · {langLabel(d.language)}
              </span>
              {d.id === last && <span className="chip">Last used</span>}
            </button>
          </li>
        ))}
      </ul>
    </main>
  );
}
