import { Link } from "react-router-dom";
import type { DoctorQuestion } from "../types";
import ReplyBox, { replyStatus } from "./ReplyBox";

function when(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata",
  });
}

/** Questions from the phone line: English first, the patient's words beneath. */
export default function QuestionList({
  questions, onClose, onChanged, showPatient = true,
}: {
  questions: DoctorQuestion[];
  onClose?: (id: number) => void;
  onChanged?: (q: DoctorQuestion) => void;
  showPatient?: boolean;
}) {
  return (
    <ul className="plain-list questions">
      {questions.map((q) => (
        <li key={q.id} className={`question${q.urgent ? " question-urgent" : ""}`}>
          <div className="question-head">
            {q.urgent && <span className="chip chip-warn">Danger sign: emergency advice given</span>}
            {q.status === "answered" && <span className="chip chip-muted">Answered by phone line</span>}
            {q.status === "closed" && <span className="chip chip-muted">Done</span>}
            {q.reply && q.reply.status !== "draft" && <span className="chip">{replyStatus(q.reply)}</span>}
            {showPatient && (
              <Link to={`/appointment/${q.appointment.id}`}>
                {q.patient.name} · token {q.appointment.token} · visit {q.appointment.date}
              </Link>
            )}
            <span className="muted">{when(q.created_at)}</span>
          </div>
          <p className="question-en">{q.question_en ?? q.question_original}</p>
          {q.question_en && <p className="muted" lang="hi">{q.question_original}</p>}
          {q.answer_given && (
            <p className="question-answer">
              <span className="label">Told the patient (from the prescription):</span> <span>{q.answer_given}</span>
            </p>
          )}
          {q.reply && q.reply.status !== "draft" && (
            <p className="question-answer">
              <span className="label">Your reply:</span> <span>{q.reply.text_en}</span>
              <br />
              <span lang={q.reply.language}>{q.reply.text_patient}</span>
            </p>
          )}
          {onChanged && q.status === "open" && <ReplyBox question={q} onChanged={onChanged} />}
          {onClose && q.status !== "closed" && q.status !== "replied" && (
            <button type="button" onClick={() => onClose(q.id)}>
              Mark done
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}
