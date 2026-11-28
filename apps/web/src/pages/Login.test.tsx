import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Login from "./Login";

const api = vi.fn();
vi.mock("../api", () => ({ api: (...args: unknown[]) => api(...args) }));
vi.mock("../auth", () => ({ useAuth: () => ({ login: vi.fn() }) }));
afterEach(() => { cleanup(); window.history.pushState({}, "", "/"); });
beforeEach(() => api.mockReset());

describe("Login page", () => {
  it("shows the Microsoft button only when the server has it switched on", async () => {
    api.mockResolvedValue({ microsoft: true });
    render(<Login />);
    const link = await screen.findByRole("link", { name: "Sign in with Microsoft" });
    expect(link.getAttribute("href")).toBe("/api/auth/microsoft/login");
  });

  it("hides the button when Microsoft sign-in is off", async () => {
    api.mockResolvedValue({ microsoft: false });
    render(<Login />);
    await waitFor(() => expect(api).toHaveBeenCalled());
    expect(screen.queryByRole("link", { name: "Sign in with Microsoft" })).toBeNull();
  });

  it("hides the button when the check gives no usable answer", async () => {
    api.mockResolvedValue(undefined);
    render(<Login />);
    await waitFor(() => expect(api).toHaveBeenCalled());
    expect(screen.queryByRole("link", { name: "Sign in with Microsoft" })).toBeNull();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeTruthy();
  });

  it("explains why Microsoft turned someone away", async () => {
    window.history.pushState({}, "", "/login?sso_error=not_approved");
    api.mockResolvedValue({ microsoft: true });
    render(<Login />);
    await screen.findByText(/has not been approved for this app/);
  });

  it("gives a general message for an unknown error code", async () => {
    window.history.pushState({}, "", "/login?sso_error=failed");
    api.mockResolvedValue({ microsoft: true });
    render(<Login />);
    await screen.findByText(/did not work/);
  });
});
