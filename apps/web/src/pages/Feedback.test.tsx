import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Feedback from "./Feedback";

const api = vi.fn();
vi.mock("../api", () => ({ api: (...args: unknown[]) => api(...args) }));
vi.mock("../auth", () => ({ useAuth: () => ({ user: { display_name: "Test User", landing: "home", pages: ["home"], role: "project_manager" } }) }));

const SURVEY = {
  version: "v1", max_text: 2000, last_sent_at: null,
  sections: [
    { id: "a", title: "Ease of use", questions: [
      { id: "q6", n: 6, kind: "scale", text: "How easy is it?", labels: ["Very Difficult", "Somewhat Difficult", "Neutral", "Somewhat Easy", "Very Easy"], na: false },
      { id: "q10", n: 10, kind: "single", text: "Any difficult tasks?", options: [{ id: "Yes", label: "Yes" }, { id: "No", label: "No" }], other: false },
      { id: "q11", n: 11, kind: "text", text: "Which tasks were difficult?", show_if: { question: "q10", answers: ["Yes"] } },
    ] },
    { id: "b", title: "Overall", questions: [
      { id: "q15", n: 15, kind: "grid", text: "How reliable is each feature?", labels: ["Very Unreliable", "Somewhat Unreliable", "Neutral", "Somewhat Reliable", "Very Reliable"], na: true,
        rows: [{ id: "Tickets", label: "Tickets" }] },
      { id: "q1", n: 1, kind: "single", text: "Your role?", options: [{ id: "Data Analyst", label: "Data Analyst" }, { id: "Other", label: "Other" }], other: true },
    ] },
  ],
};

function show() {
  return render(<MemoryRouter><Feedback /></MemoryRouter>);
}
afterEach(cleanup);
const posted = () => api.mock.calls.find((c) => c[0] === "/feedback");

beforeEach(() => {
  api.mockReset();
  localStorage.clear();
  api.mockImplementation((path: string) => (path === "/feedback/survey" ? Promise.resolve(SURVEY) : Promise.resolve({ received_at: "2026-11-13T09:41:00Z" })));
});

describe("Feedback survey", () => {
  it("says why it is asking and shows one section at a time", async () => {
    show();
    expect(await screen.findByRole("heading", { name: "Ease of use" })).toBeTruthy();
    expect(screen.getByText(/help the team decide what to fix and build next/)).toBeTruthy();
    expect(screen.getByText("Step 1 of 2")).toBeTruthy();
    expect(screen.queryByText("How reliable is each feature?")).toBeNull();
  });

  it("shows a follow-up question only when the earlier answer calls for it", async () => {
    show();
    await screen.findByText("Any difficult tasks?");
    expect(screen.queryByLabelText("Which tasks were difficult?")).toBeNull();
    fireEvent.click(screen.getByLabelText("Yes"));
    expect(screen.getByLabelText("Which tasks were difficult?")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("No"));
    expect(screen.queryByLabelText("Which tasks were difficult?")).toBeNull();
  });

  it("sends the answers and confirms they were received", async () => {
    show();
    await screen.findByText("How easy is it?");
    fireEvent.click(screen.getByRole("radio", { name: /4.*Somewhat Easy/ }));
    fireEvent.click(screen.getByRole("button", { name: /Next: Overall/ }));
    fireEvent.click(within("Tickets", /N\/A/));
    fireEvent.click(screen.getByLabelText("Other"));
    fireEvent.change(screen.getByLabelText("Please specify"), { target: { value: "Scrum master" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
    expect(await screen.findByText("Thank you. Your feedback was received.")).toBeTruthy();
    expect(JSON.parse(posted()![1].body)).toEqual({ version: "v1", answers: { q6: 4, q15: { Tickets: "na" }, q1: "Other", q1_other: "Scrum master" } });
    expect(localStorage.getItem("feedback.draft.v1")).toBeNull();
  });

  it("cannot be sent empty", async () => {
    show();
    await screen.findByText("How easy is it?");
    fireEvent.click(screen.getByRole("button", { name: /Next: Overall/ }));
    expect((screen.getByRole("button", { name: "Submit feedback" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Answer at least one question to send.")).toBeTruthy();
  });

  it("keeps the answers and says so when sending fails", async () => {
    api.mockImplementation((path: string) => (path === "/feedback/survey" ? Promise.resolve(SURVEY) : Promise.reject(new Error("The server could not be reached."))));
    show();
    await screen.findByText("How easy is it?");
    fireEvent.click(screen.getByRole("radio", { name: /5.*Very Easy/ }));
    fireEvent.click(screen.getByRole("button", { name: /Next: Overall/ }));
    fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
    expect((await screen.findByRole("alert")).textContent).toBe("The server could not be reached. Your answers are still here.");
    fireEvent.click(screen.getByRole("button", { name: "← Back" }));
    expect((screen.getByRole("radio", { name: /5.*Very Easy/ }) as HTMLInputElement).checked).toBe(true);
  });

  it("brings back a draft after leaving the page", async () => {
    const first = show();
    await screen.findByText("How easy is it?");
    fireEvent.click(screen.getByRole("radio", { name: /2.*Somewhat Difficult/ }));
    first.unmount();
    show();
    await waitFor(() => expect((screen.getByRole("radio", { name: /2.*Somewhat Difficult/ }) as HTMLInputElement).checked).toBe(true));
  });
});

/** The rating button for one row of a grid, e.g. within("Tickets", /N\/A/). */
function within(row: string, name: RegExp) {
  const group = screen.getByRole("radiogroup", { name: row });
  return Array.from(group.querySelectorAll("label")).find((l) => name.test(l.textContent ?? ""))!.querySelector("input")!;
}
