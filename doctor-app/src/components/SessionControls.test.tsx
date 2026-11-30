import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { InterpreterEvents, InterpreterFactory } from "../interpreter";
import type { InterpreterTurn } from "../types";
import SessionControls from "./SessionControls";

function fakeFactory(opts: { failStart?: string; saved?: InterpreterTurn[] } = {}) {
  const box: { events?: InterpreterEvents; start: ReturnType<typeof vi.fn>; stop: ReturnType<typeof vi.fn> } = {
    start: vi.fn(async () => {
      if (opts.failStart) throw new Error(opts.failStart);
      return {};
    }),
    stop: vi.fn(async () => opts.saved ?? []),
  };
  const factory: InterpreterFactory = (events) => {
    box.events = events;
    return { start: box.start, stop: box.stop } as never;
  };
  return { factory, box };
}

const doctorTurn: InterpreterTurn = {
  id: 1, role: "doctor", source_text: "What is the problem?", translated_text: "आपको क्या परेशानी है?", unsure: false,
  source_lang: "en-IN", target_lang: "hi-IN",
};

function setup(
  factory: InterpreterFactory, onPatientLang = vi.fn(), patientGender: "female" | "male" | null = null,
  doctorGender: "female" | "male" | null = null,
) {
  render(
    <SessionControls appointmentId={5} doctorLang="en-IN" patientLang="hi-IN" onPatientLang={onPatientLang}
      patientGender={patientGender} doctorGender={doctorGender} factory={factory} />,
  );
}

describe("interpreter controls", () => {
  it("starts with the chosen language, shows status, turns and latency, then stops", async () => {
    const { factory, box } = fakeFactory();
    setup(factory);
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(box.start).toHaveBeenCalledWith(5, "consultation", "hi-IN", null, null);
    expect(screen.getByRole("button", { name: "Stop" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: /Patient speaks/ })).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent("Listening to doctor…");

    act(() => box.events!.onStatus("translating"));
    expect(screen.getByRole("status")).toHaveTextContent("Translating…");
    act(() => box.events!.onTurn(doctorTurn));
    expect(screen.queryByText("आपको क्या परेशानी है?")).not.toBeInTheDocument(); // shown when its audio starts
    act(() => box.events!.onTiming(1, 600, 2100));
    act(() => box.events!.onStatus("speaking_to_patient"));
    expect(screen.getByRole("status")).toHaveTextContent("Speaking to patient…");

    const turn = within(screen.getByRole("list", { name: "Transcript" })).getAllByRole("listitem")[0]!;
    expect(within(turn).getByText("Doctor")).toBeInTheDocument();
    expect(within(turn).getByText("What is the problem?")).toHaveAttribute("lang", "en-IN");
    expect(within(turn).getByText("आपको क्या परेशानी है?")).toHaveAttribute("lang", "hi-IN");
    expect(within(turn).getByText("2.1 s")).toHaveClass("badge-ok");

    await userEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(box.stop).toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Start" })).toBeInTheDocument();
    expect(screen.getByText("What is the problem?")).toBeInTheDocument(); // transcript stays after Stop
  });

  it("marks a repeat request and slow turns", async () => {
    const { factory, box } = fakeFactory();
    setup(factory);
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    act(() => box.events!.onTurn({ id: 2, role: "patient", source_text: "पेट", translated_text: null, unsure: true }));
    act(() => box.events!.onTurn({ ...doctorTurn, id: 3, total_ms: 3400 }));
    const items = within(screen.getByRole("list", { name: "Transcript" })).getAllByRole("listitem");
    expect(within(items[0]!).getByText("Patient")).toBeInTheDocument();
    expect(within(items[0]!).getByText("Asked to repeat")).toBeInTheDocument();
    expect(within(items[1]!).getByText("3.4 s")).toHaveClass("badge-slow");
  });

  it("shows start errors plainly and stays stopped", async () => {
    const { factory } = fakeFactory({ failStart: "Microphone permission was denied." });
    setup(factory);
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Microphone permission was denied.");
    expect(screen.getByRole("button", { name: "Start" })).toBeEnabled();
  });

  it("uses the saved turns (with timings) after Stop", async () => {
    const saved = [{ ...doctorTurn, total_ms: 1900 }];
    const { factory, box } = fakeFactory({ saved });
    setup(factory);
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    act(() => box.events!.onTurn(doctorTurn));
    await userEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(screen.getByText("1.9 s")).toBeInTheDocument();
  });

  it("returns to Start when the connection ends by itself", async () => {
    const { factory, box } = fakeFactory();
    setup(factory);
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    act(() => box.events!.onEnded());
    expect(screen.getByRole("button", { name: "Start" })).toBeInTheDocument();
  });

  it("sends both voice choices, preselected from the booking and the doctor's profile", async () => {
    const { factory, box } = fakeFactory();
    setup(factory, vi.fn(), "female", "male");
    const patient = screen.getByRole("group", { name: "Patient voice" });
    const doctor = screen.getByRole("group", { name: "Doctor voice" });
    expect(within(patient).getByRole("button", { name: "Female" })).toHaveAttribute("aria-pressed", "true");
    expect(within(doctor).getByRole("button", { name: "Male" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(within(patient).getByRole("button", { name: "Male" }));
    await userEvent.click(within(doctor).getByRole("button", { name: "Female" }));
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(box.start).toHaveBeenCalledWith(5, "consultation", "hi-IN", "male", "female");
    expect(within(patient).getByRole("button", { name: "Female" })).toBeDisabled();
    expect(within(doctor).getByRole("button", { name: "Male" })).toBeDisabled();
  });

  it("shows the doctor's language as a read-only field beside the controls", () => {
    const { factory } = fakeFactory();
    setup(factory);
    expect(screen.getByText("Doctor speaks")).toBeInTheDocument();
    expect(screen.getByText("English")).toHaveClass("readonly-box");
  });

  it("shows corrected words with what was heard, and skipped fragments greyed out", async () => {
    const { factory, box } = fakeFactory();
    setup(factory);
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    act(() => box.events!.onTurn({ ...doctorTurn, id: 7, source_text: "Where is your pen?",
      corrected_text: "Where is your pain?", translated_text: "आपको दर्द कहाँ है?" }));
    act(() => box.events!.onTiming(7, 300, 2300));
    act(() => box.events!.onTurn({ id: 8, role: "patient", source_text: "ये।", translated_text: null,
      unsure: true, skipped: true }));
    const items = within(screen.getByRole("list", { name: "Transcript" })).getAllByRole("listitem");
    expect(within(items[0]!).getByText("Where is your pain?")).toBeInTheDocument();
    expect(within(items[0]!).getByText("heard: Where is your pen?")).toBeInTheDocument();
    expect(within(items[0]!).getByText("आपको दर्द कहाँ है?")).toBeInTheDocument();
    expect(items[1]).toHaveClass("turn-skipped");
    expect(within(items[1]!).getByText("Not translated")).toBeInTheDocument();
    expect(within(items[1]!).queryByText("Asked to repeat")).not.toBeInTheDocument();
  });
});

describe("explanation sessions", () => {
  it("explains the saved prescription as a second session and keeps the first transcript", async () => {
    const { factory, box } = fakeFactory();
    render(
      <SessionControls appointmentId={5} doctorLang="en-IN" patientLang="hi-IN" onPatientLang={vi.fn()}
        canExplain factory={factory} />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    act(() => box.events!.onTurn(doctorTurn));
    await userEvent.click(screen.getByRole("button", { name: "Stop" }));

    await userEvent.click(screen.getByRole("button", { name: "Explain prescription" }));
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(box.start).toHaveBeenLastCalledWith(5, "prescription", "hi-IN", null, null);
    expect(screen.getByText("Consultation · 1 turns")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Prescription explanation" })).toBeInTheDocument();
  });

  it("cannot explain before a prescription is saved, nor start after the visit ended", () => {
    const { factory } = fakeFactory();
    const { rerender } = render(
      <SessionControls appointmentId={5} doctorLang="en-IN" patientLang="hi-IN" onPatientLang={vi.fn()} factory={factory} />,
    );
    expect(screen.getByRole("button", { name: "Explain prescription" })).toBeDisabled();
    rerender(
      <SessionControls appointmentId={5} doctorLang="en-IN" patientLang="hi-IN" onPatientLang={vi.fn()}
        canExplain ended factory={factory} />,
    );
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  });
});

describe("patient speaking another language", () => {
  it("marks the turn and suggests switching after two in a row", async () => {
    const { factory, box } = fakeFactory();
    setup(factory);
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    const odia = { role: "patient" as const, unsure: false, source_lang: "od-IN" as const, target_lang: "en-IN" as const };
    act(() => box.events!.onTurn({ ...odia, id: 1, source_text: "ଆଉ କିଛି ଅଛି ଡାକ୍ତର?", translated_text: "Anything else, doctor?" }));
    expect(screen.getByText("Spoke Odia")).toBeInTheDocument();
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
    act(() => box.events!.onTurn({ ...odia, id: 2, source_text: "ଡକ୍ଟର ବାବୁ, ଆଉ କିଛି ଅଛି?", translated_text: "Doctor, anything else?" }));
    expect(screen.getByRole("note")).toHaveTextContent("The patient seems to be speaking Odia");
  });

  it("shows saved skipped turns as not translated, not as repeat requests", async () => {
    const saved = [{ id: 9, role: "patient" as const, source_text: "ହଁ।", translated_text: null, unsure: true, skipped: true,
      source_lang: "od-IN" as const }];
    const { factory } = fakeFactory({ saved });
    setup(factory);
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    await userEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(screen.getByText("Not translated")).toBeInTheDocument();
    expect(screen.queryByText("Asked to repeat")).not.toBeInTheDocument();
  });

  it("labels an unsure language as guessed and does not suggest switching on guesses", async () => {
    const { factory, box } = fakeFactory();
    setup(factory);
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    const bn = { role: "patient" as const, unsure: false, source_lang: "bn-IN", target_lang: "en-IN" as const, lang_guessed: true };
    act(() => box.events!.onTurn({ ...bn, id: 1, source_text: "ধন্যবাদ ডক্টর।", translated_text: "Thank you, doctor." }));
    act(() => box.events!.onTurn({ ...bn, id: 2, source_text: "আর কিছু?", translated_text: "Anything else?" }));
    expect(screen.getAllByText("Guessed Bengali")).toHaveLength(2);
    expect(screen.queryByText("Spoke Bengali")).not.toBeInTheDocument();
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  it("shows a turn the listener understood directly with its translation, marked not relayed", async () => {
    const { factory, box } = fakeFactory();
    setup(factory);
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    act(() => box.events!.onTurn({ id: 3, role: "doctor", source_text: "मुँह खोलिए।", translated_text: "Open your mouth.",
      unsure: false, relayed: false, source_lang: "hi-IN", target_lang: "en-IN" }));
    expect(screen.getByText("Open your mouth.")).toBeInTheDocument();
    expect(screen.getByText("Not relayed")).toBeInTheDocument();
  });

  it("explains why a turn was not translated in a tooltip", async () => {
    const { factory, box } = fakeFactory();
    setup(factory);
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    act(() => box.events!.onTurn({ id: 4, role: "doctor", source_text: "Blue thing the.", translated_text: null,
      unsure: true, reason: "words missing" }));
    expect(screen.getByText("Asked to repeat")).toHaveAttribute("title", "words missing");
  });

  it("removes a skipped cut-off when it is joined with its continuation", async () => {
    const { factory, box } = fakeFactory();
    setup(factory);
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    act(() => box.events!.onTurn({ id: 5, role: "doctor", source_text: "you just need to", translated_text: null,
      unsure: true, skipped: true }));
    expect(screen.getByText("you just need to")).toBeInTheDocument();
    act(() => box.events!.onTurnRemoved!(5));
    expect(screen.queryByText("you just need to")).not.toBeInTheDocument();
  });

  it("shows 'heard' only when it is in the same script; otherwise as a tooltip", async () => {
    const { factory, box } = fakeFactory();
    setup(factory);
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    act(() => box.events!.onTurn({ id: 6, role: "doctor", source_text: "से आ।", corrected_text: "Say aa.",
      translated_text: "आ करिए।", unsure: false, relayed: true }));
    expect(screen.queryByText(/heard:/)).not.toBeInTheDocument();
    expect(screen.getByText("Say aa.")).toHaveAttribute("title", "Recognised as: से आ।");
  });
});
