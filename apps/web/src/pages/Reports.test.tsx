import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Reports, { scheduleText } from "./Reports";

const api = vi.fn();
vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), api: (...args: unknown[]) => api(...args) }));
afterEach(cleanup);
beforeEach(() => api.mockReset());

const source = {
  id: "incident", label: "Incidents", has_priority: true,
  columns: ["number", "state", "category", "subcategory"].map((name) => ({ name, label: name })),
  default_columns: ["number", "category", "subcategory"],
  filters: [{ name: "state", label: "Status", values: ["New", "Closed"] }],
};
const preview = { columns: [{ name: "number", label: "Ticket Number" }], rows: [{ number: "INC1" }], total: 1, preview_rows: 50 };
const config = { source: "incident", columns: ["number"], state: "New", priority: null, category: null, group: null, period: "last_7_days", date_from: null, date_to: null };
const report = { id: 7, name: "New this week", config, frequency: null, hour: null, weekday: null, month_day: null, next_run_at: null, last_run_at: null, last_status: null, last_detail: null };

function respond(saved: object) {
  api.mockImplementation((path: string = "", init?: RequestInit) => {
    if (path === "/reports/sources") return Promise.resolve([source]);
    if (path === "/reports/saved" && !init) return Promise.resolve(saved);
    if (path.startsWith("/reports/preview")) return Promise.resolve(preview);
    return Promise.resolve({ ...report, id: 8 });
  });
}
const list = (extra: object = {}) => ({ reports: [], max: 25, email_enabled: false, email: null, timezone: "America/Chicago", ...extra });
const show = () => render(<MemoryRouter><Reports /></MemoryRouter>);

describe("Reports", () => {
  it("describes a schedule in plain words", () => {
    expect(scheduleText({ frequency: null, hour: null, weekday: null, month_day: null })).toBe("Not scheduled");
    expect(scheduleText({ frequency: "daily", hour: 0, weekday: null, month_day: null })).toBe("Every day at 12:00 AM");
    expect(scheduleText({ frequency: "weekly", hour: 8, weekday: 0, month_day: null })).toBe("Every Monday at 8:00 AM");
    expect(scheduleText({ frequency: "monthly", hour: 15, weekday: null, month_day: 5 })).toBe("On day 5 of every month at 3:00 PM");
  });

  it("opens with the default columns chosen and a preview already showing", async () => {
    respond(list());
    show();
    await screen.findByText("INC1");
    const first = api.mock.calls.find((c) => String(c[0]).startsWith("/reports/preview"))![0] as string;
    expect(decodeURIComponent(first)).toContain("columns=number,category,subcategory");
    // The long column list is folded away until asked for; the summary says what is chosen.
    expect(screen.queryByLabelText("category")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Change columns" }));
    expect((screen.getByLabelText("category") as HTMLInputElement).checked).toBe(true);
    expect((screen.getByLabelText("state") as HTMLInputElement).checked).toBe(false);
  });

  it("refreshes the preview by itself when a column changes, with no Preview button", async () => {
    respond(list());
    show();
    await screen.findByText("INC1");
    expect(screen.queryByRole("button", { name: "Preview" })).toBeNull();
    const before = api.mock.calls.filter((c) => String(c[0]).startsWith("/reports/preview")).length;
    fireEvent.click(screen.getByRole("button", { name: "Change columns" }));
    fireEvent.click(screen.getByLabelText("state"));
    await waitFor(() => {
      const calls = api.mock.calls.filter((c) => String(c[0]).startsWith("/reports/preview"));
      expect(calls.length).toBe(before + 1);
      expect(decodeURIComponent(String(calls[calls.length - 1][0]))).toContain("state");
    });
  });

  it("saves the report under the name typed", async () => {
    respond(list());
    show();
    await screen.findByText("INC1");
    fireEvent.click(screen.getByRole("button", { name: "Save report" }));
    expect(await screen.findByText("Give the report a name first.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Report name"), { target: { value: "My report" } });
    fireEvent.click(screen.getByRole("button", { name: "Save report" }));
    await waitFor(() => expect(api.mock.calls.some((c) => c[1]?.method === "POST")).toBe(true));
    const body = JSON.parse(api.mock.calls.find((c) => c[1]?.method === "POST")![1].body);
    expect(body.name).toBe("My report");
    expect(body.config).toMatchObject({ source: "incident", columns: ["number", "category", "subcategory"], period: "all" });
  });

  it("reopens a saved report into the builder", async () => {
    respond(list({ reports: [report] }));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Open" }));
    await screen.findByText(/Editing/);
    expect((screen.getByLabelText("Status") as HTMLSelectElement).value).toBe("New");
    expect((screen.getByLabelText("Opened") as HTMLSelectElement).value).toBe("last_7_days");
    expect((screen.getByLabelText("Report name") as HTMLInputElement).value).toBe("New this week");
  });

  it("asks for an email address before a report can be scheduled", async () => {
    respond(list({ reports: [report] }));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Schedule" }));
    expect(screen.getByText(/you have not added an email address yet/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save schedule" })).toBeNull();
  });

  it("says plainly when email is not connected, and offers no Email me now button", async () => {
    respond(list({ reports: [report], email: "pat@example.org" }));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Schedule" }));
    expect(screen.getByText(/Email is not connected on this server yet, so nothing will be sent/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Email me now" })).toBeNull();
  });
});
