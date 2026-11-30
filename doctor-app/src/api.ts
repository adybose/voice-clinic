import type { AppointmentDetail, DayList, Doctor } from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function get<T>(path: string): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, { headers: { Accept: "application/json" } });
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
    throw new ApiError(res.status, detail || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

export const api = {
  doctors: () => get<Doctor[]>("/api/doctors"),
  dayList: (doctorId: number, date?: string) =>
    get<DayList>(`/api/doctors/${doctorId}/appointments${date ? `?date=${encodeURIComponent(date)}` : ""}`),
  appointment: (id: number) => get<AppointmentDetail>(`/api/appointments/${id}`),
};
