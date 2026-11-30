import type { ClinicEvent } from "../types";

function time(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" });
}

function Line({ e }: { e: ClinicEvent }) {
  const p = e.payload as Record<string, string | number | undefined>;
  switch (e.kind) {
    case "sms": {
      const failed = p.status === "failed";
      return (
        <div className={failed ? "event event-warn" : "event"}>
          <span className="event-kind">SMS {String(p.status ?? "")}</span>
          {failed && <span className="event-note">Not delivered: {String(p.error ?? "unknown error")}. Read it to the patient:</span>}
          <span className="event-text" lang={String(p.language ?? "")}>
            {String(p.text ?? "")}
          </span>
        </div>
      );
    }
    case "tool":
      return (
        <div className="event">
          <span className="event-kind">Phone agent: {String(p.tool)}</span>
          {p.latency_ms != null && <span className="muted"> {String(p.latency_ms)} ms</span>}
        </div>
      );
    case "emergency":
      return (
        <div className="event event-warn">
          <span className="event-kind">Emergency advice given</span> {String(p.reason ?? "")}
        </div>
      );
    default:
      return (
        <div className="event">
          <span className="event-kind">{e.kind}</span> {String(p.event ?? "")}
        </div>
      );
  }
}

export default function EventLog({ events }: { events: ClinicEvent[] }) {
  return (
    <section className="panel" aria-labelledby="events-h">
      <h2 id="events-h">Event log</h2>
      {events.length === 0 && <p className="muted">No events yet.</p>}
      <ol className="events">
        {events.map((e) => (
          <li key={e.id}>
            <time dateTime={e.created_at}>{time(e.created_at)}</time>
            <Line e={e} />
          </li>
        ))}
      </ol>
    </section>
  );
}
