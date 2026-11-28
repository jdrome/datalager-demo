import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import Collaboration, { CollabStatus } from "./Collab";
import { hoursText, leftText, plainHours, slaHeading, slaLine, SlaStatus, targetText } from "./Sla";

const OPTIONS = [
  { id: "not_started", label: "Not started", meaning: "The team has not begun its own work on this ticket." },
  { id: "in_progress", label: "In progress", meaning: "The team is actively working on it." },
  { id: "blocked", label: "Blocked", meaning: "Stuck." },
  { id: "complete", label: "Complete", meaning: "The team's own work is finished. The ServiceNow ticket may still be open." },
];
const EMPTY = { status: "not_started", status_label: "Not started", updated_by: null, updated_at: null, notes: [], options: OPTIONS, max_note: 2000 };

function mockFetch(...bodies: unknown[]) {
  const fn = vi.fn();
  for (const body of bodies) {
    const failed = (body as { __status?: number }).__status;
    fn.mockResolvedValueOnce({ ok: !failed, status: failed ?? 200, json: async () => body });
  }
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Collaboration", () => {
  it("names the status as a collaboration status and says ServiceNow is not changed", async () => {
    mockFetch(EMPTY);
    render(<Collaboration number="INC1" />);
    expect(await screen.findByLabelText("Collaboration status")).toBeTruthy();
    expect(screen.getByText(/Nothing here changes the ticket in ServiceNow/)).toBeTruthy();
    expect(screen.queryByLabelText("Status")).toBeNull();
    expect((screen.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true); // nothing to save yet
  });

  it("saves a status and a note together, confirms, and shows the note with its author", async () => {
    const saved = { ...EMPTY, status: "in_progress", status_label: "In progress", updated_by: "Carlos", updated_at: "2026-11-14T19:20:00+00:00",
      notes: [{ id: 1, author_name: "Carlos", body: "Called the plant.", status_to: "in_progress", status_to_label: "In progress", created_at: "2026-11-14T19:20:00+00:00", edited_at: null, edited_by: null, can_edit: true, can_delete: true }],
      status_changed: true, note_added: true };
    const fetchMock = mockFetch(EMPTY, saved);
    const onChange = vi.fn();
    render(<Collaboration number="INC1" onChange={onChange} />);
    fireEvent.change(await screen.findByLabelText("Collaboration status"), { target: { value: "in_progress" } });
    fireEvent.change(screen.getByLabelText(/Work note/), { target: { value: "Called the plant." } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved the collaboration status and your note.")).toBeTruthy();
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({ collaboration_status: "in_progress", note: "Called the plant." });
    expect(screen.getByText("Called the plant.")).toBeTruthy();
    expect(screen.getByText("Carlos")).toBeTruthy();
    expect((screen.getByLabelText(/Work note/) as HTMLTextAreaElement).value).toBe("");
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ status_label: "In progress" }));
  });

  it("keeps what was typed when saving fails, and says so", async () => {
    mockFetch(EMPTY, { __status: 500, detail: "The server could not save it." });
    render(<Collaboration number="INC1" />);
    fireEvent.change(await screen.findByLabelText(/Work note/), { target: { value: "keep me" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
    expect((screen.getByLabelText(/Work note/) as HTMLTextAreaElement).value).toBe("keep me");
  });

  it("explains that Complete is about the team's work, not the ticket", async () => {
    mockFetch(EMPTY);
    render(<Collaboration number="INC1" />);
    fireEvent.change(await screen.findByLabelText("Collaboration status"), { target: { value: "complete" } });
    expect(screen.getByText(/The ServiceNow ticket may still be open/)).toBeTruthy();
  });
});

describe("editing and deleting a note", () => {
  const note = (over: object = {}) => ({ id: 7, author_name: "Carlos", body: "frist draft", status_to: null, status_to_label: null,
    created_at: "2026-11-14T19:20:00+00:00", edited_at: null, edited_by: null, can_edit: true, can_delete: true, ...over });
  const withNote = (over: object = {}) => ({ ...EMPTY, notes: [note(over)] });

  it("offers Edit and Delete only on notes the server says this person may change", async () => {
    mockFetch({ ...EMPTY, notes: [note(), note({ id: 8, author_name: "Amaya", body: "hers", can_edit: false, can_delete: false })] });
    render(<Collaboration number="INC1" />);
    await screen.findByText("frist draft");
    expect(screen.getAllByRole("button", { name: /^Edit the note/ })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: /^Delete the note/ })).toHaveLength(1);
    expect(screen.getByRole("button", { name: /^Edit the note by Carlos/ })).toBeTruthy();
  });

  it("edits in place, sends the new text, and marks the note as edited", async () => {
    const fetchMock = mockFetch(withNote(), withNote({ body: "first draft", edited_at: "2026-11-14T19:30:00+00:00" }));
    render(<Collaboration number="INC1" />);
    fireEvent.click(await screen.findByRole("button", { name: /^Edit the note/ }));
    const box = screen.getByLabelText("Edit work note") as HTMLTextAreaElement;
    expect(box.value).toBe("frist draft");
    expect((screen.getByRole("button", { name: "Save changes" }) as HTMLButtonElement).disabled).toBe(true); // nothing changed yet
    fireEvent.change(box, { target: { value: "first draft" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Changes saved.")).toBeTruthy();
    expect(fetchMock.mock.calls[1][0]).toBe("/api/tickets/INC1/collaboration/notes/7");
    expect(fetchMock.mock.calls[1][1].method).toBe("PUT");
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({ note: "first draft" });
    expect(screen.getByText("first draft")).toBeTruthy();
    expect(screen.getByText(/· edited/)).toBeTruthy();
  });

  it("asks before deleting, and Keep it deletes nothing", async () => {
    const fetchMock = mockFetch(withNote());
    render(<Collaboration number="INC1" />);
    fireEvent.click(await screen.findByRole("button", { name: /^Delete the note/ }));
    expect(screen.getByText(/Delete this note\? This cannot be undone\./)).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);                 // only the first load: nothing was deleted by the first click
    fireEvent.click(screen.getByRole("button", { name: "Keep it" }));
    expect(screen.queryByText(/Delete this note\?/)).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(screen.getByText("frist draft")).toBeTruthy();
  });

  it("deletes after the confirmation and says so", async () => {
    const fetchMock = mockFetch(withNote(), EMPTY);
    render(<Collaboration number="INC1" />);
    fireEvent.click(await screen.findByRole("button", { name: /^Delete the note/ }));
    fireEvent.click(screen.getByRole("button", { name: "Delete note" }));
    expect(await screen.findByText("Note deleted.")).toBeTruthy();
    expect(fetchMock.mock.calls[1][1].method).toBe("DELETE");
    expect(screen.queryByText("frist draft")).toBeNull();
  });

  it("shows the server's refusal and keeps the edit open", async () => {
    mockFetch(withNote(), { __status: 403, detail: "Only the person who wrote a note, or an admin, can change it." });
    render(<Collaboration number="INC1" />);
    fireEvent.click(await screen.findByRole("button", { name: /^Edit the note/ }));
    fireEvent.change(screen.getByLabelText("Edit work note"), { target: { value: "my edit" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/Only the person who wrote a note/);
    expect((screen.getByLabelText("Edit work note") as HTMLTextAreaElement).value).toBe("my edit");
  });

  it("lets the author delete a status-change entry, and says the status itself stays", async () => {
    const entry = { body: "", status_to: "in_progress", status_to_label: "In progress", can_edit: false };
    mockFetch({ ...EMPTY, status: "in_progress", status_label: "In progress", notes: [note(entry)] }, { ...EMPTY, status: "in_progress", status_label: "In progress" });
    render(<Collaboration number="INC1" />);
    await screen.findByText(/Set the collaboration status to/);
    expect(screen.queryByRole("button", { name: /^Edit the note/ })).toBeNull();      // nothing to edit
    fireEvent.click(screen.getByRole("button", { name: /^Delete the note/ }));
    expect(screen.getByText(/Delete this entry\? This cannot be undone\. The collaboration status stays “In progress”\./)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Delete note" }));
    expect(await screen.findByText("Note deleted.")).toBeTruthy();
    expect(screen.queryByText(/Set the collaboration status to/)).toBeNull();
    expect((screen.getByLabelText("Collaboration status") as HTMLSelectElement).value).toBe("in_progress");
  });

  it("says who edited when it was not the author", async () => {
    mockFetch(withNote({ edited_at: "2026-11-14T19:30:00+00:00", edited_by: "Admin Test" }));
    render(<Collaboration number="INC1" />);
    expect(await screen.findByText(/· edited by Admin Test/)).toBeTruthy();
  });
});

describe("status pills keep their own look", () => {
  it("uses different classes for collaboration and SLA", () => {
    const { container } = render(<><CollabStatus label="In progress" /><SlaStatus value="Breached" /></>);
    expect(container.querySelector(".collab-status.is-active")?.textContent).toBe("In progress");
    expect(container.querySelector(".sla.is-breached")?.textContent).toBe("Breached");
    expect(container.querySelector(".status")).toBeNull();
  });
});

describe("SLA wording", () => {
  it("writes hours the way people say them", () => {
    expect(hoursText(0.5)).toBe("30 min");
    expect(hoursText(6)).toBe("6 h");
    expect(hoursText(30)).toBe("30 h");
    expect(hoursText(78)).toBe("3 d 6 h");
    expect(leftText(-2)).toBe("2 h over");
    expect(leftText(1)).toBe("1 h left");
    expect(leftText(null)).toBe("");
  });
  it("sums up an incident in one line", () => {
    expect(slaLine({ sla_status: "Breached", sla_target_hours: 4, sla_hours_used: 6, sla_hours_left: -2 })).toBe("6 h used of a 4 h target · 2 h over");
    expect(slaLine({ sla_status: "Not available", sla_target_hours: 4, sla_hours_used: null, sla_hours_left: null })).toMatch(/not enough dates/);
  });

  it("says how many hours are left, never days, and names working-day targets as such", () => {
    expect(plainHours(66)).toBe("66 h");
    expect(leftText(66)).toBe("66 h left");
    expect(leftText(-30)).toBe("30 h over");
    expect(targetText(4, "clock")).toBe("4 h");
    expect(targetText(72, "working")).toBe("3 working days");
    expect(targetText(120, "working")).toBe("5 working days");
    expect(slaLine({ sla_status: "On track", sla_target_hours: 72, sla_hours_used: 6, sla_hours_left: 66, target_basis: "working", client_sla: true }))
      .toBe("6 h used of a 3 working days target · 66 h left (weekends not counted)");
    expect(slaLine({ sla_status: "On track", sla_target_hours: 8, sla_hours_used: 2, sla_hours_left: 6, target_basis: "clock", client_sla: true }))
      .toBe("2 h used of a 8 h target · 6 h left");
  });

  it("labels P4 as an internal target and a client target as plain SLA", () => {
    const base = { sla_status: "On track", sla_target_hours: 120, sla_hours_used: 1, sla_hours_left: 119 };
    expect(slaHeading({ ...base, target_basis: "working", client_sla: false })).toBe("SLA (internal target, no client SLA)");
    expect(slaHeading({ ...base, target_basis: "working", client_sla: true })).toBe("SLA");
    expect(slaHeading({ ...base, client_sla: true, provisional: true })).toBe("SLA (provisional target)");
  });
});
