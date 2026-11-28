import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import TicketFamily from "./TicketFamily";

const api = vi.fn();
vi.mock("../api", () => ({ api: (...args: unknown[]) => api(...args) }));

const family = {
  count: 3,
  truncated: false,
  tree: {
    kind: "restricted", type: "incident", type_label: "Incident", priority: "P1 - Critical", relation_label: null, focal: false,
    children: [
      {
        kind: "ticket", number: "INC2", type: "incident", type_label: "Incident", state: "In Progress",
        short_description: "Printer offline", relation_label: "Child incident", focal: true,
        children: [
          { kind: "ticket", number: "INC3", type: "incident", type_label: "Incident", state: "New",
            short_description: "Label jam", relation_label: "Child incident", focal: false, children: [] },
        ],
      },
    ],
  },
};
const similar = [
  { ticket_number: "INC9", type_label: "Incident", short_description: "Printer offline at plant 2", state: "Closed",
    priority: "P4 - Low", shared_words: ["printer", "offline"], resolution: "Replaced the cable." },
];

function respondWith(fam: unknown, sim: unknown) {
  api.mockImplementation(async (path: string) => {
    if (path.endsWith("/family")) return fam;
    if (path.endsWith("/similar")) return { items: sim };
    throw new Error("unexpected " + path);
  });
}

function show() {
  return render(<MemoryRouter><TicketFamily number="INC2" /></MemoryRouter>);
}

beforeEach(() => {
  localStorage.clear();
  respondWith(family, similar);
});
afterEach(cleanup);

describe("TicketFamily", () => {
  it("shows every ticket's number and status, and marks the one being viewed", async () => {
    show();
    await screen.findByText("INC3");
    expect(screen.getByText("In Progress")).toBeTruthy();
    expect(screen.getByText("You are here")).toBeTruthy();
    expect(screen.getByText("INC2").closest("[aria-current='true']")).toBeTruthy();
  });

  it("links other tickets, but not the one being viewed", async () => {
    show();
    const link = await screen.findByText("INC3");
    expect(link.closest("a")?.getAttribute("href")).toBe("/tickets/INC3");
    expect(screen.getByText("INC2").closest("a")).toBeNull();
  });

  it("shows a restricted ticket as locked: priority yes, details and link no", async () => {
    show();
    await screen.findByText("INC3");
    expect(screen.getByText("Restricted ticket")).toBeTruthy();
    expect(screen.getByText("P1 - Critical")).toBeTruthy();
    expect(screen.getByText("Restricted ticket").closest("a")).toBeNull();
    expect(screen.getByText(/do not have permission/i)).toBeTruthy();
  });

  it("collapses and re-opens the family, and remembers the choice", async () => {
    const first = show();
    await screen.findByText("INC3");
    const tree = () => screen.getByLabelText("Family tree of INC2").parentElement as HTMLElement;
    expect(tree().hidden).toBe(false);
    fireEvent.click(screen.getAllByRole("button", { name: /hide details/i })[0]);
    expect(tree().hidden).toBe(true);
    expect(screen.getByText("3 tickets in this family.")).toBeTruthy();
    first.unmount();
    show();
    await screen.findByText("INC3");
    expect(tree().hidden).toBe(true);
    fireEvent.click(screen.getAllByRole("button", { name: /show details/i })[0]);
    expect(tree().hidden).toBe(false);
  });

  it("says so when a ticket has no relatives, and offers no toggle for it", async () => {
    respondWith({ count: 1, truncated: false, tree: { kind: "ticket", number: "INC2", type_label: "Incident", state: "New",
      relation_label: null, focal: true, children: [] } }, []);
    show();
    await screen.findByText("This ticket has no parent or child tickets.");
    expect(screen.queryAllByRole("button", { name: /hide details/i })).toHaveLength(0);
    expect(screen.getByText("No similar tickets found.")).toBeTruthy();
  });

  it("lists similar tickets with shared words and how they were closed", async () => {
    show();
    await screen.findByText("INC9");
    expect(screen.getByText("printer")).toBeTruthy();
    expect(screen.getByText("Replaced the cable.")).toBeTruthy();
    expect(screen.getByText("INC9").closest("a")?.getAttribute("href")).toBe("/tickets/INC9");
  });

  it("copes with the family failing to load", async () => {
    api.mockRejectedValue(new Error("boom"));
    show();
    await waitFor(() => expect(screen.getByText("The ticket family could not be loaded.")).toBeTruthy());
  });
});
