import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { useAuth } from "../auth";
import QuestionList from "../components/QuestionList";
import type { DoctorQuestion } from "../types";

/** Doctor inbox: questions the phone line could not answer from the prescription (FR-V3). */
export default function InboxPage() {
  const { token, ready, openLogin } = useAuth();
  const [rows, setRows] = useState<DoctorQuestion[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setRows(await api.questions({ status: "all" }));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not load the inbox.");
    }
  }, []);

  useEffect(() => {
    if (ready && token) void load();
  }, [ready, token, load]);

  // While a reply call is in progress, refresh to show how it went (called / SMS).
  const calling = (rows ?? []).some((q) => q.reply?.status === "calling");
  useEffect(() => {
    if (!calling) return;
    const timer = window.setInterval(() => void load(), 10_000);
    return () => window.clearInterval(timer);
  }, [calling, load]);

  if (ready && !token) {
    return (
      <main className="page">
        <section className="panel locked">
          <p>Log in to see your patients' questions.</p>
          <button type="button" onClick={() => openLogin()}>Provider Login</button>
        </section>
      </main>
    );
  }

  const open = (rows ?? []).filter((q) => q.status === "open");
  const rest = (rows ?? []).filter((q) => q.status !== "open");
  const changed = (q: DoctorQuestion) => {
    setRows((list) => (list ?? []).map((x) => (x.id === q.id ? q : x)));
    if (q.status !== "open") window.dispatchEvent(new Event("inbox-changed"));
  };
  const close = async (id: number) => {
    try {
      await api.closeQuestion(id);
      await load();
      window.dispatchEvent(new Event("inbox-changed"));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not update the question.");
    }
  };

  return (
    <main className="page">
      <h1>Inbox</h1>
      {error && <div className="error" role="alert">{error}</div>}
      {rows === null && !error && <p className="muted">Loading…</p>}
      {rows !== null && (
        <>
          <section className="panel" aria-labelledby="open-h">
            <h2 id="open-h">Questions for you ({open.length})</h2>
            {open.length === 0 ? <p className="muted">No open questions.</p> : <QuestionList questions={open} onClose={close} onChanged={changed} />}
          </section>
          <section className="panel" aria-labelledby="rest-h">
            <details>
              <summary id="rest-h">Replied, answered by the phone line, or done ({rest.length})</summary>
              <QuestionList questions={rest} onClose={close} />
            </details>
          </section>
        </>
      )}
    </main>
  );
}
