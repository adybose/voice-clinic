import type {
  AppointmentDetail, Clinic, DayList, Doctor, DoctorProfile, Gender, InterpreterTurn, LangCode, LoggedInDoctor,
  PrescriptionItem, Roster, SavedPrescription, SessionKind, SessionStart, DoctorQuestion } from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

let authToken: string | null = null;
let onUnauthorized: (() => void) | null = null;

/** The auth provider keeps the token here so every request carries it. */
export function setAuth(token: string | null, unauthorized?: () => void) {
  authToken = token;
  if (unauthorized) onUnauthorized = unauthorized;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init.body) headers["Content-Type"] = "application/json";
  if (authToken) headers.Authorization = `Bearer ${authToken}`;
  let res: Response;
  try {
    res = await fetch(path, { ...init, method: init.method === "BLOB" ? "GET" : init.method, headers });
  } catch {
    throw new ApiError(0, "Cannot reach the clinic server. Is it running?");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = ((await res.json()) as { detail?: string }).detail ?? detail;
    } catch {
      // body was not JSON
    }
    if (res.status === 401 && authToken && !path.startsWith("/api/auth/login")) onUnauthorized?.();
    throw new ApiError(res.status, detail || `HTTP ${res.status}`);
  }
  if (res.status === 204) return undefined as T;
  if (init.method === "BLOB") return (await res.blob()) as T;
  return (await res.json()) as T;
}

const q = (date?: string) => (date ? `?date=${encodeURIComponent(date)}` : "");

export const api = {
  clinic: () => request<Clinic>("/api/clinic"),
  roster: (date?: string) => request<Roster>(`/api/roster${q(date)}`),
  doctor: (id: number) => request<DoctorProfile>(`/api/doctors/${id}`),
  dayList: (doctorId: number, date?: string) => request<DayList>(`/api/doctors/${doctorId}/appointments${q(date)}`),
  appointment: (id: number) => request<AppointmentDetail>(`/api/appointments/${id}`),
  appointmentOwner: (id: number) => request<{ doctor: Doctor }>(`/api/appointments/${id}/owner`),
  login: (email: string, password: string) =>
    request<{ token: string; doctor: LoggedInDoctor }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  logout: () => request<void>("/api/auth/logout", { method: "POST" }),
  me: () => request<LoggedInDoctor>("/api/auth/me"),
  startSession: (
    appointmentId: number, kind: SessionKind, patientLang: LangCode, patientGender: Gender | null,
    doctorGender: Gender | null,
  ) =>
    request<SessionStart>(`/api/appointments/${appointmentId}/sessions`, {
      method: "POST",
      body: JSON.stringify({
        kind, patient_lang: patientLang,
        patient_gender: patientGender ?? undefined, doctor_gender: doctorGender ?? undefined,
      }),
    }),
  prescription: (appointmentId: number) =>
    request<SavedPrescription | null>(`/api/appointments/${appointmentId}/prescription`),
  savePrescription: (
    appointmentId: number, body: { items: PrescriptionItem[]; advice: string; follow_up_date: string | null },
  ) =>
    request<SavedPrescription>(`/api/appointments/${appointmentId}/prescription`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  endVisit: (appointmentId: number) =>
    request<SavedPrescription & { warning: string | null }>(`/api/appointments/${appointmentId}/end`, { method: "POST" }),
  confirmEnd: (appointmentId: number) =>
    request<SavedPrescription>(`/api/appointments/${appointmentId}/end/confirm`, { method: "POST" }),
  /** Audio needs the login token, so it is fetched as a blob rather than linked. */
  audio: (url: string) => request<Blob>(url, { method: "BLOB" }),
  questions: (opts: { status?: "open" | "answered" | "closed" | "all"; appointmentId?: number } = {}) => {
    const p = new URLSearchParams();
    if (opts.status) p.set("status", opts.status);
    if (opts.appointmentId) p.set("appointment_id", String(opts.appointmentId));
    const qs = p.toString();
    return request<DoctorQuestion[]>(`/api/doctor-questions${qs ? `?${qs}` : ""}`);
  },
  questionCount: () => request<{ open: number; urgent: number }>("/api/doctor-questions/count"),
  closeQuestion: (id: number) => request<DoctorQuestion>(`/api/doctor-questions/${id}/close`, { method: "POST" }),
  previewReply: (id: number, text: string) =>
    request<DoctorQuestion>(`/api/doctor-questions/${id}/reply/preview`, { method: "POST", body: JSON.stringify({ text }) }),
  confirmReply: (id: number) => request<DoctorQuestion>(`/api/doctor-questions/${id}/reply/confirm`, { method: "POST" }),
  stopSession: (sessionId: number) =>
    request<{ session_id: number; ended_at: string; turns: InterpreterTurn[] }>(`/api/sessions/${sessionId}/stop`, {
      method: "POST",
    }),
};
