import { useState } from "react";
import { api, ApiError } from "../api";
import { langLabel } from "../lang";
import type { DoctorQuestion, QuestionReply } from "../types";

/** Where the reply is: the call, then the SMS that always follows. */
export function replyStatus(r: QuestionReply): string {
  const sms = r.sms_status === "sent" ? " · SMS sent" : r.sms_status === "failed" ? " · SMS failed" : "";
  switch (r.status) {
    case "calling":
      return "Calling the patient…";
    case "called":
      return `Called${r.call_seconds ? ` (${r.call_seconds} s)` : ""}${sms}`;
    case "not_reached":
      return `Not reached by phone${sms}`;
    case "call_failed":
      return `Call failed${sms}`;
    default:
      return "Draft";
  }
}

/**
 * Write a reply in English → preview the patient-language text the agent will speak
 * and an independent back-translation → Confirm. The patient is then called and sent
 * the same text by SMS.
 */
export default function ReplyBox({ question, onChanged }: { question: DoctorQuestion; onChanged: (q: DoctorQuestion) => void }) {
  const [open, setOpen] = useState(Boolean(question.reply && question.reply.status === "draft"));
  const [text, setText] = useState(question.reply?.text_en ?? "");
  const [preview, setPreview] = useState(question.reply?.status === "draft" ? question.reply : null);
  const [busy, setBusy] = useState<"preview" | "confirm" | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!open) {
    return (
      <button type="button" onClick={() => setOpen(true)}>
        Reply
      </button>
    );
  }

  const run = async (kind: "preview" | "confirm") => {
    setBusy(kind);
    setError(null);
    try {
      const q = kind === "preview" ? await api.previewReply(question.id, text) : await api.confirmReply(question.id);
      if (kind === "preview") setPreview(q.reply ?? null);
      onChanged(q);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="reply-box">
      {!preview ? (
        <>
          <label>
            <span className="label">Your reply (English)</span>
            <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} maxLength={1000} />
          </label>
          <div className="row">
            <button type="button" className="primary" disabled={!text.trim() || busy !== null} onClick={() => run("preview")}>
              {busy === "preview" ? "Preparing…" : "Preview"}
            </button>
            <button type="button" onClick={() => setOpen(false)} disabled={busy !== null}>
              Cancel
            </button>
          </div>
        </>
      ) : (
        <>
          <p className="label">The patient will hear ({langLabel(preview.language)}), and get it by SMS:</p>
          <p className="reply-patient" lang={preview.language}>{preview.text_patient}</p>
          <p className="label">Back-translation, to check (English):</p>
          <p className="reply-back">{preview.back_en}</p>
          <div className="row">
            <button type="button" className="primary" disabled={busy !== null} onClick={() => run("confirm")}>
              {busy === "confirm" ? "Saving…" : "Confirm and call the patient"}
            </button>
            <button type="button" disabled={busy !== null} onClick={() => setPreview(null)}>
              Edit
            </button>
          </div>
        </>
      )}
      {error && <div className="error" role="alert">{error}</div>}
    </div>
  );
}
