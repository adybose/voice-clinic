import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mockApi } from "../test/fixtures";
import type { SavedPrescription } from "../types";
import EndVisit from "./EndVisit";

const draft: SavedPrescription = {
  appointment_id: 1, status: "draft", advice: "Rest", follow_up_date: "2026-12-05",
  items: [{ medicine: "Paracetamol 500 mg", dose: "1 tablet", timing: "night", food_relation: "after food", duration: "5 days" }],
  patient_text: null, back_translation: null, audio_url: null, summary_en: null, summary_patient_lang: null, finalised_at: null,
};
const ready: SavedPrescription & { warning: null } = {
  ...draft, status: "ready", warning: null,
  patient_text: "आदित्य जी,\nरात को खाना खाने के बाद एक गोली, पाँच दिन तक।",
  back_translation: "Aditya ji,\nOne tablet at night after food, for five days.",
  audio_url: "/api/appointments/1/prescription/audio",
  summary_en: "Sore throat since morning; paracetamol prescribed.",
  summary_patient_lang: "सुबह से गले में दर्द; पैरासिटामोल दी गई।",
};

function Harness({ initial }: { initial: SavedPrescription | null }) {
  const [rx, setRx] = useState(initial);
  return <EndVisit appointmentId={1} rx={rx} patientLang="hi-IN" onChange={setRx} />;
}

beforeEach(() => {
  localStorage.setItem("voice-clinic.token", "tok-shetty");
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:rx"), revokeObjectURL: vi.fn() }));
});
afterEach(() => vi.unstubAllGlobals());

describe("end visit", () => {
  it("asks for a saved prescription first", () => {
    mockApi({});
    render(<Harness initial={null} />);
    expect(screen.getByText("Save the prescription first.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "End visit" })).not.toBeInTheDocument();
  });

  it("prepares the patient version for review, then confirms", async () => {
    const calls = mockApi({
      "POST /api/appointments/1/end": ready,
      "/api/appointments/1/prescription/audio": {},
      "POST /api/appointments/1/end/confirm": { ...ready, status: "final", finalised_at: "2026-12-01T05:00:00Z" },
    });
    render(<Harness initial={draft} />);
    await userEvent.click(screen.getByRole("button", { name: "End visit" }));

    expect(await screen.findByText("Paracetamol 500 mg: 1 tablet, night, after food, 5 days")).toBeInTheDocument();
    expect(screen.getByText(/One tablet at night after food/)).toBeInTheDocument();
    expect(screen.getByText(/रात को खाना खाने के बाद एक गोली/)).toHaveAttribute("lang", "hi-IN");
    expect(screen.getByText("Sore throat since morning; paracetamol prescribed.")).toBeInTheDocument();
    expect(await screen.findByLabelText("Prescription audio")).toHaveAttribute("src", "blob:rx");
    expect(calls).toContain("GET /api/appointments/1/prescription/audio");

    await userEvent.click(screen.getByRole("button", { name: "Confirm and end visit" }));
    expect(await screen.findByRole("heading", { name: "Visit ended" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm and end visit" })).not.toBeInTheDocument();
  });

  it("regenerates on request and shows errors plainly", async () => {
    const calls = mockApi({
      "POST /api/appointments/1/end": { status: 503, body: { detail: "Could not prepare the patient's version. Please try again." } },
      "/api/appointments/1/prescription/audio": {},
    });
    render(<Harness initial={ready} />);
    await userEvent.click(screen.getByRole("button", { name: "Regenerate" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Please try again.");
    expect(calls.filter((c) => c === "POST /api/appointments/1/end")).toHaveLength(1);
  });
});
