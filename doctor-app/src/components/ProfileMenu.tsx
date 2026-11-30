import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { initials } from "../lang";

export default function ProfileMenu() {
  const { doctor, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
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
        aria-label={`${doctor.name} menu`}
        onClick={() => setOpen((o) => !o)}
      >
        {initials(doctor.name)}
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
