import type { LangCode } from "./types";

export const LANG_LABEL: Record<LangCode, string> = {
  "hi-IN": "हिन्दी · Hindi",
  "od-IN": "ଓଡ଼ିଆ · Odia",
  "en-IN": "English",
  "kn-IN": "ಕನ್ನಡ · Kannada",
};

export const PATIENT_LANGS: LangCode[] = ["hi-IN", "od-IN"];

export function langLabel(code: string): string {
  return LANG_LABEL[code as LangCode] ?? code;
}

/** ISO date (YYYY-MM-DD) plus n days, computed in UTC so local time zones never shift it. */
export function addDays(iso: string, n: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

export function formatDay(iso: string): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-IN", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
}

const STORAGE_KEY = "voice-clinic.doctor";

export function rememberDoctor(id: number): void {
  try {
    localStorage.setItem(STORAGE_KEY, String(id));
  } catch {
    // private mode or blocked storage: the picker simply shows again
  }
}

export function rememberedDoctor(): number | null {
  try {
    const v = localStorage.getItem(STORAGE_KEY);
    return v ? Number(v) : null;
  } catch {
    return null;
  }
}
