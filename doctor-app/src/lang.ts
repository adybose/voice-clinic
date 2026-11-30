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

export function formatDay(iso: string, opts: Intl.DateTimeFormatOptions = {}): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-IN", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "UTC",
    ...opts,
  });
}

export function initials(name: string): string {
  return name
    .replace(/^Dr\.?\s+/i, "")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join("");
}


/** The writing system of a text: decides whether "heard: …" is worth showing beside it. */
export function scriptOf(text: string): "latin" | "devanagari" | "odia" | "kannada" | "other" | null {
  for (const ch of text) {
    const cp = ch.codePointAt(0)!;
    if (cp >= 0x0900 && cp <= 0x097f) return "devanagari";
    if (cp >= 0x0b00 && cp <= 0x0b7f) return "odia";
    if (cp >= 0x0c80 && cp <= 0x0cff) return "kannada";
    if (/[A-Za-z]/.test(ch)) return "latin";
    if (cp > 0x024f && /\p{L}/u.test(ch)) return "other";
  }
  return null;
}
