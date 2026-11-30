import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { initials } from "../lang";

export default function ProfileMenu() {
  const { doctor, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [waiting, setWaiting] = useState(0);

  // Open questions from the phone line: a badge on the avatar, refreshed every minute.
  useEffect(() => {
    if (!doctor) return;
    let live = true;
    const load = () =>
      api.questionCount().then((c) => live && setWaiting(c.open)).catch(() => undefined);
    void load();
    const timer = window.setInterval(load, 60_000);
    window.addEventListener("inbox-changed", load);
    return () => {
      live = false;
      window.clearInterval(timer);
      window.removeEventListener("inbox-changed", load);
    };
  }, [doctor]);
  const wrap = useRef<HTMLDivElement>(null);
  const first = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    first.current?.focus();
    const onDown = (e: MouseEvent) => {
      if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (!doctor) return null;
  return (
    <div className="menu-wrap" ref={wrap}>
      <button
        className="avatar"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`${doctor.name} menu${waiting ? `, ${waiting} open questions` : ""}`}
        onClick={() => setOpen((o) => !o)}
      >
        {initials(doctor.name)}
        {waiting > 0 && <span className="avatar-badge" aria-hidden="true">{waiting}</span>}
      </button>
      {open && (
        <div className="menu" role="menu" aria-label={doctor.name}>
          <div className="menu-head">
            <strong>{doctor.name}</strong>
            <span className="muted">{doctor.department}</span>
          </div>
          <button
            ref={first}
            role="menuitem"
            onClick={() => {
              setOpen(false);
              navigate(`/doctor/${doctor.id}`);
            }}
          >
            Profile
          </button>
          <button
            role="menuitem"
            onClick={() => {
              setOpen(false);
              navigate("/inbox");
            }}
          >
            Inbox{waiting > 0 ? ` (${waiting})` : ""}
          </button>
          <button
            role="menuitem"
            onClick={async () => {
              setOpen(false);
              await logout();
              navigate("/");
            }}
          >
            Logout
          </button>
        </div>
      )}
    </div>
  );
}
