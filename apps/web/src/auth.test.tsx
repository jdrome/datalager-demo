import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setUnauthorizedHandler } from "./api";
import { AuthProvider, useAuth } from "./auth";

function Who() {
  const { user, loading } = useAuth();
  return <p data-testid="who">{loading ? "loading" : user ? user.username : "nobody"}</p>;
}

/** Answers each /api path with a status and body; anything else is a 404. */
function stubFetch(answers: Record<string, [number, unknown]>) {
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    const [status, body] = answers[url] ?? [404, { detail: "Not found" }];
    return { ok: status >= 200 && status < 300, status, json: async () => body, init };
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

const guest = { username: "guest", display_name: "Guest", role: "process_excellence", pages: ["home"], landing: "home", avatar_version: null, public_demo: true };
const amaya = { username: "amaya", display_name: "Amaya", role: "project_manager", pages: ["home"], landing: "home", avatar_version: null };

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setUnauthorizedHandler(() => {});
});

describe("AuthProvider", () => {
  it("lets a visitor into the public demo as the guest, with no sign-in", async () => {
    const fetchMock = stubFetch({ "/api/auth/me": [401, { detail: "Not signed in" }], "/api/auth/public-demo": [200, guest] });
    render(<AuthProvider><Who /></AuthProvider>);
    await waitFor(() => expect(screen.getByTestId("who").textContent).toBe("guest"));
    const demoCall = fetchMock.mock.calls.find(([url]) => url === "/api/auth/public-demo");
    expect(demoCall?.[1]?.method).toBe("POST");
  });

  it("on a normal site (where the demo entry is a 404) leaves the visitor signed out", async () => {
    stubFetch({ "/api/auth/me": [401, { detail: "Not signed in" }] });
    render(<AuthProvider><Who /></AuthProvider>);
    await waitFor(() => expect(screen.getByTestId("who").textContent).toBe("nobody"));
  });

  it("does not ask for the demo when someone is already signed in", async () => {
    const fetchMock = stubFetch({ "/api/auth/me": [200, amaya] });
    render(<AuthProvider><Who /></AuthProvider>);
    await waitFor(() => expect(screen.getByTestId("who").textContent).toBe("amaya"));
    expect(fetchMock.mock.calls.some(([url]) => url === "/api/auth/public-demo")).toBe(false);
  });
});
