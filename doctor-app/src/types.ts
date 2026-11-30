export type LangCode = "hi-IN" | "od-IN" | "en-IN" | "kn-IN";

export interface Doctor {
  id: number;
  name: string;
  department: string;
  language: LangCode;
  languages: string[];
  gender?: Gender | null;
}

export interface DoctorProfile extends Doctor {
  email: string | null;
  mobile: string | null;
}

export interface LoggedInDoctor extends Doctor {
  email: string | null;
}

export interface Clinic {
  hospital_name: string;
  timezone: string;
  today: string;
  now: string;
}

export interface RosterDoctor extends Doctor {
  hours: string;
  booked: number;
  free: number;
}

export interface Roster {
  date: string;
  departments: string[];
  doctors: RosterDoctor[];
}

export interface PatientRef {
  name: string | null;
  name_original: string | null;
  age: number | null;
  gender?: Gender | null;
  language: LangCode;
}

export type Gender = "female" | "male";

export interface AppointmentSummary {
  id: number;
  token: number;
  date: string;
  time: string;
  status: string;
  department: string;
  patient: PatientRef;
  complaint_en?: string | null;
  complaint_original?: string;
}

export interface DayList {
  doctor: Doctor;
  date: string;
  can_open: boolean;
  appointments: AppointmentSummary[];
}

export interface ClinicEvent {
  id: number;
  kind: "call" | "sms" | "tool" | "emergency" | string;
  created_at: string;
  payload: Record<string, unknown>;
}

export interface AppointmentDetail extends AppointmentSummary {
  complaint_en: string | null;
  complaint_original: string;
  since_when: string | null;
  since_when_en: string | null;
  current_medicines: string | null;
  current_medicines_en: string | null;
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

export type SessionKind = "consultation" | "prescription";

export interface SessionStart {
  session_id: number;
  kind: SessionKind;
  doctor_lang: LangCode;
  patient_lang: LangCode;
  doctor_gender?: Gender | null;
  patient_gender?: Gender | null;
  connection_url: string;
  ice_servers: string[];
}

export interface InterpreterTurn {
  id: number;
  role: "doctor" | "patient";
  role_source?: string;
  source_text: string;
  corrected_text?: string | null;
  translated_text: string | null;
  unsure: boolean;
  skipped?: boolean;
  relayed?: boolean; // false: nothing was spoken (skipped, or the listener understood the words directly)
  /** Translation received but its audio has not started yet. */
  pending?: boolean;
  reason?: string;
  source_lang?: string; // the language heard (may be Bengali, Tamil, … for a patient)
  lang_guessed?: boolean; // the recognizer wasn't sure which language it was
  lang_probability?: number | null;
  target_lang?: LangCode;
  stt_ms?: number | null;
  translate_ms?: number | null;
  tts_first_audio_ms?: number | null;
  total_ms?: number | null;
}

export type InterpreterStatus =
  | "idle" | "connecting" | "listening_doctor" | "listening_patient" | "translating"
  | "speaking_to_patient" | "speaking_to_doctor";

export interface SavedPrescription {
  appointment_id: number;
  status: "draft" | "ready" | "final";
  items: PrescriptionItem[];
  advice: string;
  follow_up_date: string | null;
  patient_text: string | null;
  back_translation: string | null;
  audio_url: string | null;
  summary_en: string | null;
  summary_patient_lang: string | null;
  finalised_at: string | null;
}


/** A question from the post-visit phone line (doctor inbox). */
export interface DoctorQuestion {
  id: number;
  created_at: string;
  status: "open" | "answered" | "closed" | "replied";
  urgent: boolean;
  question_en: string | null;
  question_original: string;
  answer_given: string | null;
  patient: { name: string; name_original: string | null };
  appointment: { id: number; date: string; token: number };
  reply?: QuestionReply | null;
}

/** The doctor's reply (T7.3): reviewed, then called and sent by SMS. */
export interface QuestionReply {
  status: "draft" | "calling" | "called" | "not_reached" | "call_failed";
  language: string;
  text_en: string;
  text_patient: string;
  back_en: string;
  call_seconds: number | null;
  call_error: string | null;
  sms_status: "queued" | "sent" | "failed" | null;
}
