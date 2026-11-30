import { Link } from "react-router-dom";
import type { DoctorQuestion } from "../types";

function when(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata",
  });
}

/** Questions from the phone line: English first, the patient's words beneath. */
export default function QuestionList({
  questions, onClose, showPatient = true,
}: { questions: DoctorQuestion[]; onClose?: (id: number) => void; showPatient?: boolean }) {
  return (
    <ul className="plain-list questions">
      {questions.map((q) => (
        <li key={q.id} className={`question${q.urgent ? " question-urgent" : ""}`}>
          <div className="question-head">
            {q.urgent && <span className="chip chip-warn">Danger sign: emergency advice given</span>}
            {q.status === "answered" && <span className="chip chip-muted">Answered by phone line</span>}
            {q.status === "closed" && <span className="chip chip-muted">Done</span>}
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
          {onClose && q.status !== "closed" && (
            <button type="button" onClick={() => onClose(q.id)}>
              Mark done
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}
