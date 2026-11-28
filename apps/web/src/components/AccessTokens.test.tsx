import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import AccessTokens from "./AccessTokens";

const api = vi.fn();
vi.mock("../api", () => ({ api: (...args: unknown[]) => api(...args) }));
afterEach(cleanup);
beforeEach(() => api.mockReset());

const base = { enabled: true, max_active: 5, default_days: 30, max_days: 90 };
const token = { id: 1, name: "Laptop", hint: "dlg_AbCd…", created_at: "2026-11-01T10:00:00+00:00",
  expires_at: "2026-12-01T10:00:00+00:00", last_used_at: null, revoked_at: null, active: true };

describe("AccessTokens", () => {
  it("lists tokens by name and hint, never a secret", async () => {
    api.mockResolvedValue({ ...base, tokens: [token, { ...token, id: 2, name: "Old", active: false, revoked_at: "2026-11-02T00:00:00+00:00" }] });
    render(<AccessTokens />);
    await screen.findByText("Laptop");
    expect(screen.getAllByText("dlg_AbCd…").length).toBe(2);
    expect(screen.getAllByText(/never used/).length).toBe(2);
    expect(screen.getByText(/^Revoked/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Revoke Old" })).toBeNull();
  });

  it("says so when the feature is switched off", async () => {
    api.mockResolvedValue({ ...base, enabled: false, tokens: [] });
    render(<AccessTokens />);
    await screen.findByText(/switched off on this server/);
    expect(screen.queryByRole("button", { name: "Create token" })).toBeNull();
  });

  it("shows a new token once, with the server address", async () => {
    api.mockResolvedValueOnce({ ...base, tokens: [] });
    render(<AccessTokens />);
    fireEvent.change(await screen.findByPlaceholderText(/Claude Desktop/), { target: { value: "Desk" } });
    api.mockResolvedValueOnce({ ...token, name: "Desk", token: "dlg_SECRET-VALUE" });
    api.mockResolvedValueOnce({ ...base, tokens: [{ ...token, name: "Desk" }] });
    fireEvent.click(screen.getByRole("button", { name: "Create token" }));
    await screen.findByText("dlg_SECRET-VALUE");
    expect(screen.getByText(/will not be shown again/)).toBeTruthy();
    expect(screen.getByText(/\/api\/mcp$/, { selector: "code" })).toBeTruthy();
    const post = api.mock.calls.find((c) => c[0] === "/mcp-tokens" && c[1]?.method === "POST")!;
    expect(JSON.parse(post[1].body)).toEqual({ name: "Desk", days: 30 });
    fireEvent.click(screen.getByRole("button", { name: "I have saved it" }));
    expect(screen.queryByText("dlg_SECRET-VALUE")).toBeNull();
  });

  it("asks twice before revoking", async () => {
    api.mockResolvedValue({ ...base, tokens: [token] });
    render(<AccessTokens />);
    const button = await screen.findByRole("button", { name: "Revoke Laptop" });
    fireEvent.click(button);
    expect(api).not.toHaveBeenCalledWith("/mcp-tokens/1", expect.anything());
    fireEvent.click(screen.getByRole("button", { name: "Revoke Laptop" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/mcp-tokens/1", { method: "DELETE" }));
  });

  it("shows the server's reason when creation is refused", async () => {
    api.mockResolvedValueOnce({ ...base, tokens: [] });
    render(<AccessTokens />);
    fireEvent.change(await screen.findByPlaceholderText(/Claude Desktop/), { target: { value: "x" } });
    api.mockRejectedValueOnce(new Error("You can have 5 active tokens. Revoke one first."));
    fireEvent.click(screen.getByRole("button", { name: "Create token" }));
    await screen.findByText(/You can have 5 active tokens/);
  });
});
