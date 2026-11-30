import { vi } from "vitest";
import type { AppointmentDetail, DayList, Doctor } from "../types";

export const doctors: Doctor[] = [
  { id: 1, name: "Dr. Ananya Rao", department: "General Medicine", language: "en-IN" },
  { id: 2, name: "Dr. Suresh Gowda", department: "General Medicine", language: "kn-IN" },
  { id: 7, name: "Dr. Vikram Shetty", department: "ENT", language: "en-IN" },
];

export function day(date: string, appointments: DayList["appointments"]): DayList {
  return { doctor: doctors[2], date, appointments };
}

export const shettyTomorrow = day("2026-12-01", [
  {
    id: 1, token: 1, date: "2026-12-01", time: "09:00", status: "booked", department: "ENT",
    patient: { name: "आदित्य बोस", age: 35, language: "hi-IN" },
    complaint_en: "Sore throat since morning.", complaint_original: "गले में दर्द है",
  },
  {
    id: 2, token: 2, date: "2026-12-01", time: "09:15", status: "booked", department: "ENT",
    patient: { name: "Ruby Bose", age: 65, language: "od-IN" },
    complaint_en: "Throat pain.", complaint_original: "ଗଳା ବିନ୍ଧୁଛି",
  },
]);

export const detail: AppointmentDetail = {
  ...shettyTomorrow.appointments[1],
  since_when: "ସକାଳୁ", current_medicines: "ନାହିଁ", phone_masked: "••••9337",
  doctor: doctors[2],
  language_pair: { doctor: "en-IN", patient: "od-IN" },
  events: [
    { id: 9, kind: "sms", created_at: "2026-11-30T08:18:32Z",
      payload: { status: "failed", error: "Twilio error 21608: unverified number", language: "od-IN",
                 text: "City General Hospital: Ruby Bose ଜୀ, ଟୋକନ ନମ୍ବର 2।", to: "••••9337" } },
    { id: 8, kind: "tool", created_at: "2026-11-30T08:18:32Z", payload: { tool: "book_appointment", latency_ms: 812 } },
  ],
};

/** Replace fetch with a router of path → JSON body (or status code). */
export function mockApi(routes: Record<string, unknown>) {
  const calls: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    calls.push(url);
    const body = routes[url];
    if (body === undefined) return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  return calls;
}
