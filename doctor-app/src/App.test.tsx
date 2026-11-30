import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { day, detail, doctors, mockApi, shettyTomorrow } from "./test/fixtures";

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("doctor picker", () => {
  it("lists doctors and opens the chosen doctor's day, remembering the choice", async () => {
    mockApi({ "/api/doctors": doctors, "/api/doctors/7/appointments": day("2026-11-30", []) });
    renderAt("/");
    await userEvent.click(await screen.findByRole("button", { name: /Dr. Vikram Shetty/ }));
    expect(await screen.findByText("No patients booked for this day.")).toBeInTheDocument();
    expect(localStorage.getItem("voice-clinic.doctor")).toBe("7");
  });

  it("shows the Kannada doctor's language", async () => {
    mockApi({ "/api/doctors": doctors });
    renderAt("/");
    expect(await screen.findByRole("button", { name: /Dr. Suresh Gowda.*Kannada/ })).toBeInTheDocument();
  });

  it("shows a retry when the server is down", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("network"); }));
    renderAt("/");
    expect(await screen.findByRole("alert")).toHaveTextContent("Cannot reach the clinic server");
  });
});

describe("appointment list", () => {
  it("switches to tomorrow and shows token, name, age, language and English complaint", async () => {
    const calls = mockApi({
      "/api/doctors/7/appointments": day("2026-11-30", []),
      "/api/doctors/7/appointments?date=2026-12-01": shettyTomorrow,
    });
    renderAt("/doctor/7");
    await screen.findByText("No patients booked for this day.");
    await userEvent.click(screen.getByRole("button", { name: /Tomorrow/ }));

    const rows = await screen.findAllByRole("button", { name: /Token/ });
    expect(rows).toHaveLength(2);
    const first = within(rows[0]);
    expect(first.getByLabelText("Token 1")).toHaveTextContent("1");
    expect(first.getByText("आदित्य बोस")).toBeInTheDocument();
    expect(first.getByText(", 35 y")).toBeInTheDocument();
    expect(first.getByText(/Hindi/)).toBeInTheDocument();
    expect(first.getByText("Sore throat since morning.")).toBeInTheDocument();
    expect(within(rows[1]).getByText(/Odia/)).toBeInTheDocument();
    expect(calls).toContain("/api/doctors/7/appointments?date=2026-12-01");
  });
});

describe("appointment detail", () => {
  it("shows the complaint, language pair with override, and the SMS fallback text", async () => {
    mockApi({ "/api/appointments/2": detail });
    renderAt("/appointment/2");

    expect(await screen.findByText("Throat pain.")).toBeInTheDocument();
    expect(screen.getByText("ଗଳା ବିନ୍ଧୁଛି")).toBeInTheDocument();
    expect(screen.getByText(/phone ••••9337/)).toBeInTheDocument();

    const select = screen.getByRole("combobox", { name: /Patient speaks/ });
    expect(select).toHaveValue("od-IN");
    await userEvent.selectOptions(select, "hi-IN");
    expect(select).toHaveValue("hi-IN");
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();

    const log = screen.getByRole("region", { name: "Event log" });
    expect(within(log).getByText(/Not delivered: Twilio error 21608/)).toBeInTheDocument();
    expect(within(log).getByText("City General Hospital: Ruby Bose ଜୀ, ଟୋକନ ନମ୍ବର 2।")).toBeInTheDocument();
    expect(within(log).getByText(/book_appointment/)).toBeInTheDocument();
  });

  it("adds and removes prescription rows", async () => {
    mockApi({ "/api/appointments/2": detail });
    renderAt("/appointment/2");
    await screen.findByText("Throat pain.");
    await userEvent.click(screen.getByRole("button", { name: "Add medicine" }));
    expect(screen.getByRole("group", { name: "Medicine 2" })).toBeInTheDocument();
    await userEvent.type(screen.getAllByRole("textbox", { name: "Medicine" })[1], "Paracetamol");
    await userEvent.click(screen.getByRole("button", { name: "Remove medicine 1" }));
    expect(screen.queryByRole("group", { name: "Medicine 2" })).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Medicine" })).toHaveValue("Paracetamol");
    expect(screen.getByRole("button", { name: "Save prescription" })).toBeDisabled();
  });

  it("shows an error for an unknown appointment", async () => {
    mockApi({});
    renderAt("/appointment/99");
    expect(await screen.findByRole("alert")).toHaveTextContent("not found");
  });
});
