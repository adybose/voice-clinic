import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth";

export default function LoginModal() {
  const { loginOpen, closeLogin, login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const dialog = useRef<HTMLDivElement>(null);
  const emailInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!loginOpen) return;
    setError(null);
    setPassword("");
    emailInput.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeLogin();
      if (e.key !== "Tab" || !dialog.current) return;
      // keep focus inside the dialog
      const items = dialog.current.querySelectorAll<HTMLElement>("input, button:not([disabled])");
      const firstEl = items[0];
      const lastEl = items[items.length - 1];
      if (e.shiftKey && document.activeElement === firstEl) {
        e.preventDefault();
        lastEl?.focus();
      } else if (!e.shiftKey && document.activeElement === lastEl) {
        e.preventDefault();
        firstEl?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [loginOpen, closeLogin]);

  if (!loginOpen) return null;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const doctor = await login(email, password);
      navigate(`/doctor/${doctor.id}`);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="backdrop" onMouseDown={(e) => e.target === e.currentTarget && closeLogin()}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="login-h" ref={dialog}>
        <h2 id="login-h">Provider login</h2>
        <form onSubmit={submit}>
          <label>
            <span className="label">Email</span>
            <input
              ref={emailInput}
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label>
            <span className="label">Password</span>
            <input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
          {import.meta.env.DEV && <p className="muted small">Demo: every doctor's password is 1234.</p>}
          <div className="modal-actions">
            <button type="button" onClick={closeLogin}>
              Cancel
            </button>
            <button type="submit" className="primary" disabled={busy}>
              {busy ? "Logging in…" : "Log in"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
