export type LangCode = "hi-IN" | "od-IN" | "en-IN" | "kn-IN";

export interface Doctor {
  id: number;
  name: string;
  department: string;
  language: LangCode;
}

export interface AppointmentSummary {
  id: number;
  token: number;
  date: string;
  time: string;
  status: string;
  department: string;
  patient: { name: string | null; age: number | null; language: LangCode };
  complaint_en: string | null;
  complaint_original: string;
}

export interface DayList {
  doctor: Doctor;
  date: string;
  appointments: AppointmentSummary[];
}

export interface ClinicEvent {
  id: number;
  kind: "call" | "sms" | "tool" | "emergency" | string;
  created_at: string;
  payload: Record<string, unknown>;
}

export interface AppointmentDetail extends AppointmentSummary {
  since_when: string | null;
  current_medicines: string | null;
  phone_masked: string;
  doctor: Doctor;
  language_pair: { doctor: LangCode; patient: LangCode };
  events: ClinicEvent[];
}

export interface PrescriptionItem {
  medicine: string;
  dose: string;
  timing: string;
  food_relation: string;
  duration: string;
}
