import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import Layout from "./Layout";

const user = vi.fn();
vi.mock("../auth", () => ({ useAuth: () => ({ user: user(), logout: vi.fn() }) }));
afterEach(cleanup);

function menuFor(pages: string[], role: string) {
  user.mockReturnValue({ username: "x", display_name: "Test User", role, pages, landing: pages[0], avatar_version: null });
  render(<MemoryRouter><Layout /></MemoryRouter>);
  return screen.getAllByRole("link", { name: /^(Home|Dashboards|Reports|Tickets|AI Assistant|Import|Learn|Settings)$/ }).map((a) => a.textContent);
}

describe("Layout menu", () => {
  it("shows an Import tab only to people whose pages include it", () => {
    expect(menuFor(["home", "dashboards", "reports", "tickets", "ai", "import", "learn", "settings"], "admin")).toContain("Import");
    cleanup();
    expect(menuFor(["home", "dashboards", "reports", "tickets", "ai", "learn", "settings"], "project_manager")).not.toContain("Import");
  });

  it("gives a team member just Tickets, Learn and Settings", () => {
    expect(menuFor(["tickets", "learn", "settings"], "team_member")).toEqual(["Tickets", "Learn", "Settings"]);
  });

  it("has a Menu button for small screens that opens and closes the menu", () => {
    menuFor(["tickets", "learn", "settings"], "team_member");
    const button = screen.getByRole("button", { name: "Open menu" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(button);
    expect(screen.getByRole("button", { name: "Close menu" }).getAttribute("aria-expanded")).toBe("true");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.getByRole("button", { name: "Open menu" })).toBeTruthy();
  });

  it("has a Find a ticket box: a ticket number opens the ticket, words search", () => {
    user.mockReturnValue({ username: "x", display_name: "Test User", role: "team_member", pages: ["tickets", "learn", "settings"], landing: "tickets", avatar_version: null });
    const Where = () => { const l = useLocation(); return <p data-testid="where">{l.pathname + l.search}</p>; };
    render(
      <MemoryRouter initialEntries={["/learn"]}>
        <Routes><Route element={<Layout />}><Route path="*" element={<Where />} /></Route></Routes>
      </MemoryRouter>,
    );
    const box = screen.getByRole("searchbox", { name: /Find a ticket/ });
    fireEvent.change(box, { target: { value: " inc0012345 " } });
    fireEvent.submit(box);
    expect(screen.getByTestId("where").textContent).toBe("/tickets/INC0012345");
    fireEvent.change(box, { target: { value: "vpn down" } });
    fireEvent.submit(box);
    expect(screen.getByTestId("where").textContent).toBe("/tickets?q=vpn%20down");
  });

  it("on the public demo says the tickets are invented, and offers no Sign out or feedback", () => {
    user.mockReturnValue({ username: "guest", display_name: "Guest", role: "process_excellence", pages: ["home", "tickets", "learn", "settings"], landing: "home", avatar_version: null, public_demo: true });
    render(<MemoryRouter><Layout /></MemoryRouter>);
    expect(screen.getByRole("note").textContent).toMatch(/invented/);
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
    expect(screen.queryByRole("link", { name: /Give feedback/ })).toBeNull();
  });

  it("on a normal site has Sign out and no demo note", () => {
    user.mockReturnValue({ username: "x", display_name: "Test User", role: "team_member", pages: ["tickets", "learn", "settings"], landing: "tickets", avatar_version: null });
    render(<MemoryRouter><Layout /></MemoryRouter>);
    expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
    expect(screen.queryByRole("note")).toBeNull();
    expect(screen.getByRole("link", { name: /Give feedback/ })).toBeTruthy();
  });

  it("offers no ticket search to someone who cannot open Tickets", () => {
    menuFor(["learn", "settings"], "team_member");
    expect(screen.queryByRole("searchbox")).toBeNull();
  });
});
