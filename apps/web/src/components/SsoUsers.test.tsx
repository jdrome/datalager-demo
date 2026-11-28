import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import SsoUsers from "./SsoUsers";

const api = vi.fn();
vi.mock("../api", () => ({ api: (...args: unknown[]) => api(...args) }));
afterEach(cleanup);
beforeEach(() => api.mockReset());

const roles = ["project_manager", "process_excellence", "team_member", "admin"];
const base = { enabled: true, redirect_uri: "https://site.example/api/auth/microsoft/callback", roles, own_id: null, accounts: [] as { username: string; display_name: string; role: string }[] };
const pat = { id: 1, email: "pat@example.org", display_name: "Pat", role: "team_member", signed_in: false, last_sign_in: null, link_username: null };

describe("SsoUsers", () => {
  it("lists approved people with their sign-in status", async () => {
    api.mockResolvedValue({ ...base, users: [pat, { ...pat, id: 2, email: "kim@example.org", display_name: "Kim", signed_in: true }] });
    render(<SsoUsers />);
    await screen.findByText("Pat");
    expect(screen.getByText("Has not signed in yet")).toBeTruthy();
    expect(screen.getByText("Has signed in")).toBeTruthy();
  });

  it("tells administrators the address to register when Microsoft is not switched on", async () => {
    api.mockResolvedValue({ ...base, enabled: false, users: [] });
    render(<SsoUsers />);
    await screen.findByText(/not switched on for this server yet/);
    expect(screen.getByText("https://site.example/api/auth/microsoft/callback")).toBeTruthy();
  });

  it("approves a person with the chosen role", async () => {
    api.mockResolvedValueOnce({ ...base, users: [] });
    render(<SsoUsers />);
    fireEvent.change(await screen.findByPlaceholderText(/organisation/), { target: { value: "new@example.org" } });
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "New Person" } });
    fireEvent.change(screen.getByLabelText("Role"), { target: { value: "project_manager" } });
    api.mockResolvedValueOnce({ id: 3 });
    api.mockResolvedValueOnce({ ...base, users: [] });
    fireEvent.click(screen.getByRole("button", { name: "Approve this person" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/sso-users", expect.objectContaining({ method: "POST" })));
    const post = api.mock.calls.find((c) => c[1]?.method === "POST")!;
    expect(JSON.parse(post[1].body)).toEqual({ email: "new@example.org", display_name: "New Person", role: "project_manager", link_username: null });
  });

  it("links an approval to an existing account and starts from that account's name and role", async () => {
    api.mockResolvedValueOnce({ ...base, users: [], accounts: [{ username: "amaya", display_name: "Amaya", role: "project_manager" }] });
    render(<SsoUsers />);
    fireEvent.change(await screen.findByPlaceholderText(/organisation/), { target: { value: "amaya@example.org" } });
    fireEvent.change(screen.getByLabelText(/Same person as an existing account/), { target: { value: "amaya" } });
    expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("Amaya");
    expect((screen.getByLabelText("Role") as HTMLSelectElement).value).toBe("project_manager");
    api.mockResolvedValueOnce({ id: 4 });
    api.mockResolvedValueOnce({ ...base, users: [] });
    fireEvent.click(screen.getByRole("button", { name: "Approve this person" }));
    await waitFor(() => expect(api.mock.calls.some((c) => c[1]?.method === "POST")).toBe(true));
    const post = api.mock.calls.find((c) => c[1]?.method === "POST")!;
    expect(JSON.parse(post[1].body)).toEqual({ email: "amaya@example.org", display_name: "Amaya", role: "project_manager", link_username: "amaya" });
  });

  it("changes a role from the list", async () => {
    api.mockResolvedValue({ ...base, users: [pat] });
    render(<SsoUsers />);
    fireEvent.change(await screen.findByLabelText("Role for pat@example.org"), { target: { value: "admin" } });
    await waitFor(() => expect(api).toHaveBeenCalledWith("/sso-users/1", { method: "PATCH", body: JSON.stringify({ role: "admin" }) }));
  });

  it("asks twice before removing", async () => {
    api.mockResolvedValue({ ...base, users: [pat] });
    render(<SsoUsers />);
    fireEvent.click(await screen.findByRole("button", { name: "Remove pat@example.org" }));
    expect(api).not.toHaveBeenCalledWith("/sso-users/1", expect.objectContaining({ method: "DELETE" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove pat@example.org" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/sso-users/1", { method: "DELETE" }));
  });

  it("does not offer to remove or change your own approval", async () => {
    api.mockResolvedValue({ ...base, own_id: 1, users: [pat] });
    render(<SsoUsers />);
    await screen.findByText(/\(you\)/);
    expect(screen.queryByRole("button", { name: /Remove/ })).toBeNull();
  });
});
