import { useEffect, useState } from "react";

/** Date and time in the clinic's time zone, e.g. "Mon, 30 Nov · 15:04". */
export default function Clock({ timeZone }: { timeZone: string }) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 30_000);
    return () => clearInterval(t);
  }, []);
  const day = now.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", timeZone });
  const time = now.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone });
  return (
    <time className="clock" dateTime={now.toISOString()} aria-label={`${day}, ${time}`}>
      {day} · {time}
    </time>
  );
}
