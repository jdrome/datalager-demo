import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PrefsProvider, usePrefs } from "./prefs";

const user = vi.fn();
vi.mock("./auth", () => ({ useAuth: () => ({ user: user() }) }));

let setPrefRef: ReturnType<typeof usePrefs>["setPref"];
function Probe() {
  const { prefs, setPref } = usePrefs();
  setPrefRef = setPref;
  return <p data-testid="order">{prefs.home_order.join(",")}</p>;
}

function stubFetch() {
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    const value = init?.method === "PUT" ? JSON.parse(String(init.body)).value : undefined;
    const body = url === "/api/prefs" ? { dashboard_order: [], home_order: [], theme: "system", report_email: null, tour_seen: false, email_enabled: false } : { key: "x", value };
    return { ok: true, status: 200, json: async () => body };
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("PrefsProvider", () => {
  it("on the public demo keeps a choice in this browser only and never sends it to the server", async () => {
    user.mockReturnValue({ username: "guest", public_demo: true });
    const fetchMock = stubFetch();
    render(<PrefsProvider><Probe /></PrefsProvider>);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/api/prefs", expect.anything()));
    await act(async () => { await setPrefRef("home_order", ["a", "b"]); });
    expect(screen.getByTestId("order").textContent).toBe("a,b");
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(false);
  });

  it("for a signed-in person still saves the choice on the server", async () => {
    user.mockReturnValue({ username: "amaya" });
    const fetchMock = stubFetch();
    render(<PrefsProvider><Probe /></PrefsProvider>);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/api/prefs", expect.anything()));
    await act(async () => { await setPrefRef("home_order", ["a", "b"]); });
    expect(fetchMock.mock.calls.some(([url, init]) => url === "/api/prefs/home_order" && init?.method === "PUT")).toBe(true);
    expect(screen.getByTestId("order").textContent).toBe("a,b");
  });
});
