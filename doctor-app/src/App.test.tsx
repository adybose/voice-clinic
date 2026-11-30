import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { DoctorProfile, DoctorQuestion } from "./types";
import { ananya, dayList, detail, mockApi, roster, shetty } from "./test/fixtures";

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

afterEach(() => vi.unstubAllGlobals());

const shettyDay = {
  "/api/doctors/7": shetty,
  "/api/doctors/7/appointments": dayList("2026-11-30", false, []),
  "/api/doctors/7/appointments?date=2026-12-01": (auth: DoctorProfile | null) => dayList("2026-12-01", auth?.id === 7),
};

async function logIn(email: string) {
  await userEvent.click(await screen.findByRole("button", { name: "Provider Login" }));
  const dialog = screen.getByRole("dialog", { name: "Provider login" });
  await userEvent.type(within(dialog).getByLabelText("Email"), email);
  await userEvent.type(within(dialog).getByLabelText("Password"), "1234");
  await userEvent.click(within(dialog).getByRole("button", { name: "Log in" }));
}

describe("landing", () => {
  it("shows the hospital, clock and today's roster, filtered by department", async () => {
    mockApi({ "/api/roster": roster });
    renderAt("/");
    expect(await screen.findByRole("link", { name: "City General Hospital" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Today's roster" })).toBeInTheDocument();
    expect(await screen.findAllByRole("button", { name: /^Dr\./ })).toHaveLength(3);
    expect(screen.queryByText(/Monday, 30 November/)).not.toBeInTheDocument(); // date lives in the top bar only
    expect(document.querySelector(".clock")).not.toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "ENT" }));
    const cards = screen.getAllByRole("button", { name: /^Dr\./ });
    expect(cards).toHaveLength(1);
    expect(cards[0]).toHaveTextContent("Dr. Vikram Shetty");
    expect(cards[0]).toHaveTextContent("English, Kannada");
    expect(cards[0]).toHaveTextContent("1 patient");

    await userEvent.click(screen.getByRole("button", { name: "Gynaecology" }));
    expect(screen.getByText("No doctors on duty in Gynaecology today.")).toBeInTheDocument();
  });

  it("opens a doctor's page with profile details", async () => {
    mockApi({ "/api/roster": roster, ...shettyDay });
    renderAt("/");
    await userEvent.click(await screen.findByRole("button", { name: /Dr. Vikram Shetty/ }));
    const profile = await screen.findByRole("region", { name: "Profile" });
    expect(within(profile).getByText("ENT")).toBeInTheDocument();
    expect(within(profile).getByRole("link", { name: shetty.email! })).toHaveAttribute("href", `mailto:${shetty.email}`);
    expect(within(profile).getByText("+91 90000 00007")).toBeInTheDocument();
    expect(screen.queryByText("Change doctor")).not.toBeInTheDocument();
  });
});

describe("login", () => {
  it("rejects a wrong password", async () => {
    mockApi({ "/api/roster": roster });
    renderAt("/");
    await userEvent.click(await screen.findByRole("button", { name: "Provider Login" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Email"), shetty.email!);
    await userEvent.type(within(dialog).getByLabelText("Password"), "0000");
    await userEvent.click(within(dialog).getByRole("button", { name: "Log in" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Email or password is not correct.");
  });

  it("logs in to the doctor's page, shows the profile menu, and logs out", async () => {
    mockApi({ "/api/roster": roster, ...shettyDay });
    renderAt("/");
    await logIn(shetty.email!);

    expect(await screen.findByRole("heading", { name: "Dr. Vikram Shetty" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Provider Login" })).not.toBeInTheDocument();
    const avatar = screen.getByRole("button", { name: "Dr. Vikram Shetty menu" });
    expect(avatar).toHaveTextContent("VS");

    await userEvent.click(avatar);
    const menu = screen.getByRole("menu");
    expect(within(menu).getByRole("menuitem", { name: "Profile" })).toBeInTheDocument();
    await userEvent.click(within(menu).getByRole("menuitem", { name: "Logout" }));
    expect(await screen.findByRole("heading", { name: "Today's roster" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Provider Login" })).toBeInTheDocument();
    expect(localStorage.getItem("voice-clinic.token")).toBeNull();
  });
});

describe("doctor page", () => {
  it("logged out: rows are disabled and complaints hidden", async () => {
    mockApi(shettyDay);
    renderAt("/doctor/7");
    await screen.findByText("No patients booked for this day.");
    await userEvent.click(screen.getByRole("button", { name: /Tomorrow/ }));
    const rows = await screen.findAllByRole("button", { name: /Token/ });
    expect(rows).toHaveLength(2);
    rows.forEach((r) => expect(r).toBeDisabled());
    expect(within(rows[0]!).getByText("Aditya Bose")).toBeInTheDocument();
    expect(screen.queryByText("Sore throat.")).not.toBeInTheDocument();
    expect(screen.getByText("Log in as Dr. Vikram Shetty to open appointments.")).toBeInTheDocument();
  });

  it("another doctor cannot open them", async () => {
    localStorage.setItem("voice-clinic.token", "tok-ananya");
    mockApi(shettyDay);
    renderAt("/doctor/7");
    await screen.findByText("No patients booked for this day.");
    await userEvent.click(screen.getByRole("button", { name: /Tomorrow/ }));
    const rows = await screen.findAllByRole("button", { name: /Token/ });
    expect(rows[0]).toBeDisabled();
    expect(screen.getByText(/You are logged in as Dr. Ananya Rao/)).toBeInTheDocument();
    expect(ananya.id).toBe(1);
  });

  it("the owner sees complaints and opens the appointment", async () => {
    localStorage.setItem("voice-clinic.token", "tok-shetty");
    mockApi({ ...shettyDay, "/api/appointments/1": detail });
    renderAt("/doctor/7");
    await screen.findByText("No patients booked for this day.");
    await userEvent.click(screen.getByRole("button", { name: /Tomorrow/ }));
    const rows = await screen.findAllByRole("button", { name: /Token/ });
    expect(rows[0]).toBeEnabled();
    expect(within(rows[0]!).getByText("Sore throat.")).toBeInTheDocument();
    await userEvent.click(rows[0]!);
    expect(await screen.findByRole("heading", { name: /Aditya Bose/ })).toBeInTheDocument();
  });
});

describe("appointment page", () => {
  it("shows the English name and English details with the patient's own words", async () => {
    localStorage.setItem("voice-clinic.token", "tok-shetty");
    mockApi({ "/api/appointments/1": detail });
    renderAt("/appointment/1");

    expect(await screen.findByRole("heading", { name: /Aditya Bose, 35 y/ })).toBeInTheDocument();
    expect(screen.getByText("आदित्य बोस")).toBeInTheDocument();
    expect(screen.queryByText("Dr. Vikram Shetty")).not.toBeInTheDocument();
    // Complaint, Since and Current medicines are three labelled rows: English, then the patient's words.
    const details = screen.getByRole("region", { name: "Patient details" });
    const terms = within(details).getAllByRole("term").map((t) => t.textContent);
    expect(terms).toEqual(["Complaint", "Since", "Current medicines"]);
    const values = within(details).getAllByRole("definition");
    for (const [i, [en, orig]] of [
      ["Sore throat.", "गले में दर्द है"],
      ["Since morning.", "सुबह से।"],
      ["No, only gargled.", "नहीं, बस गार्गिल किए थे।"],
    ].entries()) {
      expect(within(values[i]!).getByText(en!)).toBeInTheDocument();
      expect(within(values[i]!).getByText(orig!)).toHaveAttribute("lang", "hi-IN");
    }

    const select = screen.getByRole("combobox", { name: /Patient speaks/ });
    await userEvent.selectOptions(select, "od-IN");
    expect(select).toHaveValue("od-IN");
    const log = screen.getByRole("region", { name: "Event log" });
    expect(within(log).getByText(/Not delivered: Twilio error 21608/)).toBeInTheDocument();
  });

  it("is locked without a login and fetches no patient data", async () => {
    const calls = mockApi({ "/api/appointments/1/owner": { doctor: shetty } });
    renderAt("/appointment/1");
    expect(await screen.findByText(/This appointment belongs to/)).toHaveTextContent("Dr. Vikram Shetty");
    expect(calls).not.toContain("GET /api/appointments/1");
    expect(screen.getAllByRole("button", { name: "Provider Login" }).length).toBeGreaterThan(0);
  });

  it("is locked for another doctor", async () => {
    localStorage.setItem("voice-clinic.token", "tok-ananya");
    mockApi({
      "/api/appointments/1": { status: 403, body: { detail: "This appointment belongs to another doctor." } },
      "/api/appointments/1/owner": { doctor: shetty },
    });
    renderAt("/appointment/1");
    expect(await screen.findByText(/You are logged in as Dr. Ananya Rao/)).toBeInTheDocument();
  });

  it("adds and removes prescription rows", async () => {
    localStorage.setItem("voice-clinic.token", "tok-shetty");
    mockApi({ "/api/appointments/1": detail });
    renderAt("/appointment/1");
    await screen.findByText("Sore throat.");
    await userEvent.click(screen.getByRole("button", { name: "Add medicine" }));
    await userEvent.type(screen.getAllByRole("textbox", { name: "Medicine" })[1]!, "Paracetamol");
    await userEvent.click(screen.getByRole("button", { name: "Remove medicine 1" }));
    expect(screen.getByRole("textbox", { name: "Medicine" })).toHaveValue("Paracetamol");
  });

  it("saves the prescription with only filled rows, and reports validation", async () => {
    localStorage.setItem("voice-clinic.token", "tok-shetty");
    const sent: unknown[] = [];
    mockApi({
      "/api/appointments/1": detail,
      "PUT /api/appointments/1/prescription": (_auth: unknown, body: unknown) => {
        sent.push(body);
        return { appointment_id: 1, status: "draft", ...(body as object), patient_text: null, back_translation: null,
                 audio_url: null, summary_en: null, summary_patient_lang: null, finalised_at: null };
      },
    });
    renderAt("/appointment/1");
    await screen.findByText("Sore throat.");
    await userEvent.type(screen.getByRole("textbox", { name: "Dose" }), "1 tablet");
    await userEvent.click(screen.getByRole("button", { name: "Save prescription" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Each medicine needs a name.");
    await userEvent.type(screen.getByRole("textbox", { name: "Medicine" }), "Paracetamol 500 mg");
    await userEvent.click(screen.getByRole("button", { name: "Add medicine" }));
    await userEvent.click(screen.getByRole("button", { name: "Save prescription" }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(sent).toEqual([{ items: [{ medicine: "Paracetamol 500 mg", dose: "1 tablet", timing: "", food_relation: "",
      duration: "" }], advice: "", follow_up_date: null }]);
  });

  it("shows a final prescription read-only", async () => {
    localStorage.setItem("voice-clinic.token", "tok-shetty");
    mockApi({
      "/api/appointments/1": detail,
      "/api/appointments/1/prescription": { appointment_id: 1, status: "final", advice: "Rest", follow_up_date: null,
        items: [{ medicine: "Paracetamol", dose: "1", timing: "night", food_relation: "after food", duration: "5 days" }],
        patient_text: "रात को एक गोली।", back_translation: "One tablet at night.", audio_url: null,
        summary_en: "s", summary_patient_lang: "स", finalised_at: "2026-12-01T05:00:00Z" },
    });
    renderAt("/appointment/1");
    expect(await screen.findByDisplayValue("Paracetamol")).toBeDisabled();
    expect(screen.getByText("The visit has ended. This prescription is final.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save prescription" })).not.toBeInTheDocument();
  });
});


describe("inbox", () => {
  const question = (over: Partial<DoctorQuestion> = {}): DoctorQuestion => ({
    id: 5, created_at: "2026-11-30T10:00:00+00:00", status: "open", urgent: false,
    question_en: "Can I drink tea?", question_original: "क्या मैं चाय पी सकता हूँ?", answer_given: null,
    patient: { name: "Aditya Bose", name_original: "आदित्य" }, appointment: { id: 1, date: "2026-11-30", token: 3 },
    ...over,
  });

  it("lists open questions first, shows what the phone line answered, and marks done", async () => {
    localStorage.setItem("voice-clinic.token", "tok-shetty");
    let closed = false;
    const calls = mockApi({
      "/api/doctor-questions/count": () => ({ open: closed ? 0 : 1, urgent: 0 }),
      "/api/doctor-questions?status=all": () => [
        question({ status: closed ? "closed" : "open" }),
        question({ id: 6, status: "answered", question_en: "Before or after food?", question_original: "खाने से पहले या बाद?",
          answer_given: "खाना खाने के बाद।" }),
      ],
      "POST /api/doctor-questions/5/close": () => {
        closed = true;
        return question({ status: "closed" });
      },
    });
    renderAt("/inbox");
    expect(await screen.findByRole("heading", { name: "Questions for you (1)" })).toBeInTheDocument();
    expect(screen.getByText("Can I drink tea?")).toBeInTheDocument();
    expect(screen.getByText("क्या मैं चाय पी सकता हूँ?")).toBeInTheDocument();
    expect(screen.getByText("खाना खाने के बाद।")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /1 open questions/ })).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Mark done" })[0]!);
    expect(calls).toContain("POST /api/doctor-questions/5/close");
    expect(await screen.findByRole("heading", { name: "Questions for you (0)" })).toBeInTheDocument();
  });

  it("flags a question with a danger sign", async () => {
    localStorage.setItem("voice-clinic.token", "tok-shetty");
    mockApi({
      "/api/doctor-questions/count": { open: 1, urgent: 1 },
      "/api/doctor-questions?status=all": [question({ urgent: true, question_en: "Breathing trouble after the medicine" })],
    });
    renderAt("/inbox");
    expect(await screen.findByText("Danger sign: emergency advice given")).toBeInTheDocument();
  });

  it("asks a logged-out visitor to log in", async () => {
    mockApi({});
    renderAt("/inbox");
    expect(await screen.findByText("Log in to see your patients' questions.")).toBeInTheDocument();
  });

  it("shows the visit's questions on the appointment page", async () => {
    localStorage.setItem("voice-clinic.token", "tok-shetty");
    mockApi({ "/api/appointments/1": detail, "/api/doctor-questions?appointment_id=1": [question()] });
    renderAt("/appointment/1");
    expect(await screen.findByRole("heading", { name: "Questions after the visit" })).toBeInTheDocument();
    expect(screen.getByText("Can I drink tea?")).toBeInTheDocument();
  });

  it("replies: preview the Hindi text and back-translation, then confirm the call and SMS", async () => {
    localStorage.setItem("voice-clinic.token", "tok-shetty");
    const draft = { status: "draft" as const, language: "hi-IN", text_en: "Come back after 5 days.",
      text_patient: "पाँच दिन बाद दोबारा दिखाने आइए।", back_en: "Come back after five days.",
      call_seconds: null, call_error: null, sms_status: null };
    let state: "open" | "draft" | "calling" = "open";
    const calls = mockApi({
      "/api/doctor-questions/count": () => ({ open: state === "calling" ? 0 : 1, urgent: 0 }),
      "/api/doctor-questions?status=all": () => [question({
        status: state === "calling" ? "replied" : "open",
        reply: state === "open" ? null : { ...draft, status: state === "calling" ? "calling" : "draft" } })],
      "POST /api/doctor-questions/5/reply/preview": (_: unknown, body: unknown) => {
        expect(body).toEqual({ text: "Come back after 5 days." });
        state = "draft";
        return question({ reply: draft });
      },
      "POST /api/doctor-questions/5/reply/confirm": () => {
        state = "calling";
        return question({ status: "replied", reply: { ...draft, status: "calling" } });
      },
    });
    renderAt("/inbox");
    await userEvent.click(await screen.findByRole("button", { name: "Reply" }));
    await userEvent.type(screen.getByLabelText("Your reply (English)"), "Come back after 5 days.");
    await userEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByText("पाँच दिन बाद दोबारा दिखाने आइए।")).toBeInTheDocument();
    expect(screen.getByText("Come back after five days.")).toBeInTheDocument();
    expect(calls).not.toContain("POST /api/doctor-questions/5/reply/confirm"); // nothing sent before Confirm
    await userEvent.click(screen.getByRole("button", { name: "Confirm and call the patient" }));
    expect(calls).toContain("POST /api/doctor-questions/5/reply/confirm");
    expect(await screen.findByText("Calling the patient…")).toBeInTheDocument();
  });

  it("shows how the reply reached the patient", async () => {
    localStorage.setItem("voice-clinic.token", "tok-shetty");
    const reply = { status: "called" as const, language: "hi-IN", text_en: "Come back after 5 days.",
      text_patient: "पाँच दिन बाद दोबारा दिखाने आइए।", back_en: "x", call_seconds: 42, call_error: null, sms_status: "sent" as const };
    mockApi({
      "/api/doctor-questions/count": { open: 0, urgent: 0 },
      "/api/doctor-questions?status=all": [question({ status: "replied", reply }),
        question({ id: 7, status: "replied", reply: { ...reply, status: "not_reached", call_seconds: 0 } })],
    });
    renderAt("/inbox");
    expect(await screen.findByText("Called (42 s) · SMS sent")).toBeInTheDocument();
    expect(screen.getByText("Not reached by phone · SMS sent")).toBeInTheDocument();
  });

  it("lets the doctor edit after the preview", async () => {
    localStorage.setItem("voice-clinic.token", "tok-shetty");
    mockApi({
      "/api/doctor-questions/count": { open: 1, urgent: 0 },
      "/api/doctor-questions?status=all": [question()],
      "POST /api/doctor-questions/5/reply/preview": question({ reply: { status: "draft", language: "hi-IN",
        text_en: "Yes.", text_patient: "हाँ।", back_en: "Yes.", call_seconds: null, call_error: null, sms_status: null } }),
    });
    renderAt("/inbox");
    await userEvent.click(await screen.findByRole("button", { name: "Reply" }));
    await userEvent.type(screen.getByLabelText("Your reply (English)"), "Yes.");
    await userEvent.click(screen.getByRole("button", { name: "Preview" }));
    await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
    expect(screen.getByLabelText("Your reply (English)")).toHaveValue("Yes.");
  });
});
