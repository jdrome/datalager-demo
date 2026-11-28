import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import AuditLog from "./AuditLog";

const api = vi.fn();
vi.mock("../api", () => ({ api: (...args: unknown[]) => api(...args) }));
afterEach(cleanup);

const entries = [
  { id: 1, kind: "first_seen", headline: "First loaded", recorded_at: "2026-11-01T10:00:00+00:00", source: "load",
    loaded_by: null, file_name: null, servicenow_updated_at: "2026-10-30T08:15:00", changes: [],
    state: [{ field: "priority", value: "P3 - Average" }, { field: "assigned_to", value: "Ben Test" }] },
  { id: 2, kind: "changed", headline: "Reassigned", recorded_at: "2026-11-02T10:00:00+00:00", source: "import",
    loaded_by: "Admin Test", file_name: "update.csv", servicenow_updated_at: null,
    changes: [{ field: "assigned_to", old: "Ben Test", new: "Eve Test" }],
    state: [{ field: "assigned_to", value: "Eve Test" }] },
];

describe("AuditLog", () => {
  it("lists each entry with who loaded it and what changed from and to", async () => {
    api.mockResolvedValue({ entries });
    render(<AuditLog number="INC1" />);
    await screen.findByText("Reassigned");
    expect(screen.getByText("First loaded")).toBeTruthy();
    expect(screen.getByText(/loaded by Admin Test/)).toBeTruthy();
    expect(screen.getByText(/update\.csv/)).toBeTruthy();
    expect(screen.getByText("Assigned to", { selector: ".audit-field" })).toBeTruthy();
    expect(screen.getAllByText("Ben Test").length).toBeGreaterThan(0);
    expect(screen.getByText("Eve Test", { selector: ".audit-new span" })).toBeTruthy();
    expect(api).toHaveBeenCalledWith("/tickets/INC1/audit");
  });

  it("is honest that times are load times", async () => {
    api.mockResolvedValue({ entries });
    render(<AuditLog number="INC1" />);
    await screen.findByText("Reassigned");
    expect(screen.getByText(/not when it happened in ServiceNow/)).toBeTruthy();
  });

  it("handles an empty log and a failure", async () => {
    api.mockResolvedValueOnce({ entries: [] });
    const first = render(<AuditLog number="INC1" />);
    await screen.findByText("Nothing has been recorded for this ticket yet.");
    first.unmount();
    api.mockRejectedValueOnce(new Error("boom"));
    render(<AuditLog number="INC1" />);
    await screen.findByText("The audit log could not be loaded.");
  });
});
