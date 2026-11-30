import { vi } from "vitest";
import type { AppointmentDetail, Clinic, DayList, DoctorProfile, Roster } from "../types";

export const clinic: Clinic = {
  hospital_name: "City General Hospital", timezone: "Asia/Kolkata", today: "2026-11-30", now: "2026-11-30T09:30:00+00:00",
};

const base = { hours: "09:00–13:00", free: 14 };
export const roster: Roster = {
  date: "2026-11-30",
  departments: ["General Medicine", "Paediatrics", "Gynaecology", "Orthopaedics", "Dermatology", "ENT"],
  doctors: [
    { id: 1, name: "Dr. Ananya Rao", department: "General Medicine", language: "en-IN", languages: ["English", "Hindi"], booked: 2, ...base },
    { id: 2, name: "Dr. Suresh Gowda", department: "General Medicine", language: "kn-IN", languages: ["Kannada", "English"], booked: 0, ...base },
    { id: 7, name: "Dr. Vikram Shetty", department: "ENT", language: "en-IN", languages: ["English", "Kannada"], booked: 1, ...base },
  ],
};

export const shetty: DoctorProfile = {
  id: 7, name: "Dr. Vikram Shetty", department: "ENT", language: "en-IN", languages: ["English", "Kannada"],
  email: "vikram.shetty@citygeneralhospital.example", mobile: "+91 90000 00007",
};
export const ananya: DoctorProfile = { ...shetty, id: 1, name: "Dr. Ananya Rao", department: "General Medicine",
  email: "ananya.rao@citygeneralhospital.example", mobile: "+91 90000 00001", languages: ["English", "Hindi"] };

const rows: DayList["appointments"] = [
  { id: 1, token: 1, date: "2026-12-01", time: "09:00", status: "booked", department: "ENT",
    patient: { name: "Aditya Bose", name_original: "आदित्य बोस", age: 35, language: "hi-IN" },
    complaint_en: "Sore throat.", complaint_original: "गले में दर्द है" },
  { id: 2, token: 2, date: "2026-12-01", time: "09:15", status: "booked", department: "ENT",
    patient: { name: "Ruby Bose", name_original: "Ruby Bose", age: 65, language: "od-IN" },
    complaint_en: "Throat pain.", complaint_original: "ଗଳା ବିନ୍ଧୁଛି" },
];

/** What the API returns: complaints only for the owning doctor. */
export function dayList(date: string, owner: boolean, list = rows): DayList {
  return {
    doctor: shetty, date, can_open: owner,
    appointments: owner ? list : list.map(({ complaint_en: _e, complaint_original: _o, ...r }) => r),
  };
}

export const detail: AppointmentDetail = {
  ...rows[0]!,
  complaint_en: "Sore throat.", complaint_original: "गले में दर्द है",
  since_when: "सुबह से।", since_when_en: "Since morning.",
  current_medicines: "नहीं, बस गार्गिल किए थे।", current_medicines_en: "No, only gargled.",
  phone_masked: "••••9337", doctor: shetty, language_pair: { doctor: "en-IN", patient: "hi-IN" },
  events: [
    { id: 9, kind: "sms", created_at: "2026-11-30T08:18:32Z",
      payload: { status: "failed", error: "Twilio error 21608: unverified number", language: "hi-IN",
                 text: "City General Hospital: Aditya Bose जी, टोकन नंबर 1।", to: "••••9337" } },
    { id: 8, kind: "tool", created_at: "2026-11-30T08:18:32Z", payload: { tool: "book_appointment", latency_ms: 812 } },
  ],
};

const TOKENS: Record<string, DoctorProfile> = { "tok-shetty": shetty, "tok-ananya": ananya };

type Handler = (auth: DoctorProfile | null, body: unknown) => unknown;

/**
 * A fake Clinic API. `routes` maps "METHOD path" (or just a GET path) to a body or a
 * handler that gets the logged-in doctor. Login accepts both demo doctors with "1234".
 */
export function mockApi(routes: Record<string, unknown | Handler> = {}) {
  const calls: string[] = [];
  const all: Record<string, unknown | Handler> = {
    "/api/clinic": clinic,
    "POST /api/auth/login": (_: unknown, body: unknown) => {
      const { email, password } = body as { email: string; password: string };
      const doc = Object.entries(TOKENS).find(([, d]) => d.email === email);
      if (!doc || password !== "1234") return { status: 401, body: { detail: "Email or password is not correct." } };
      return { token: doc[0], doctor: doc[1] };
    },
    "POST /api/auth/logout": { status: 204 },
    "/api/auth/me": (auth: DoctorProfile | null) => auth ?? { status: 401, body: { detail: "Please log in." } },
    ...routes,
  };
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    calls.push(`${method} ${url}`);
    const headers = (init?.headers ?? {}) as Record<string, string>;
    const auth = TOKENS[(headers.Authorization ?? "").replace("Bearer ", "")] ?? null;
    let entry = all[`${method} ${url}`] ?? (method === "GET" ? all[url] : undefined);
    if (typeof entry === "function") entry = (entry as Handler)(auth, init?.body ? JSON.parse(String(init.body)) : null);
    if (entry === undefined) return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
    const e = entry as { status?: number; body?: unknown };
    if (e && typeof e === "object" && typeof e.status === "number") {
      return new Response(e.status === 204 ? null : JSON.stringify(e.body ?? {}), { status: e.status });
    }
    return new Response(JSON.stringify(entry), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  return calls;
}
