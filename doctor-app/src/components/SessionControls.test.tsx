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

function setup(factory: InterpreterFactory, onPatientLang = vi.fn()) {
  render(<SessionControls appointmentId={5} doctorLang="en-IN" patientLang="hi-IN" onPatientLang={onPatientLang} factory={factory} />);
}

describe("interpreter controls", () => {
  it("starts with the chosen language, shows status, turns and latency, then stops", async () => {
    const { factory, box } = fakeFactory();
    setup(factory);
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(box.start).toHaveBeenCalledWith(5, "consultation", "hi-IN");
    expect(screen.getByRole("button", { name: "Stop" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: /Patient speaks/ })).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent("Listening to doctor…");

    act(() => box.events!.onStatus("translating"));
    expect(screen.getByRole("status")).toHaveTextContent("Translating…");
    act(() => box.events!.onTurn(doctorTurn));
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
});
