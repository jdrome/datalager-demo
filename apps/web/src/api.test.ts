import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, query, setUnauthorizedHandler, uploadCsv } from "./api";

function respond(status: number, body: unknown) {
  return vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  setUnauthorizedHandler(() => {});
});

describe("query", () => {
  it("builds a query string and skips empty values", () => {
    expect(query({ q: "vpn", type: "", state: undefined, limit: 25, offset: 0 })).toBe("?q=vpn&limit=25&offset=0");
    expect(query({})).toBe("");
  });
  it("escapes special characters", () => {
    expect(query({ q: "a&b c" })).toBe("?q=a%26b+c");
  });
});

describe("api", () => {
  it("calls /api on the same origin with the cookie and returns the JSON", async () => {
    const fetchMock = respond(200, { ok: true });
    vi.stubGlobal("fetch", fetchMock);
    expect(await api("/tickets")).toEqual({ ok: true });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/tickets");
    expect(fetchMock.mock.calls[0][1].credentials).toBe("same-origin");
  });

  it("raises an error carrying the server's message", async () => {
    vi.stubGlobal("fetch", respond(404, { detail: "Ticket not found" }));
    await expect(api("/tickets/X")).rejects.toMatchObject({ status: 404, message: "Ticket not found" });
  });

  it("uses a generic message for validation errors and non-JSON failures", async () => {
    vi.stubGlobal("fetch", respond(422, { detail: [{ msg: "bad" }] }));
    await expect(api("/x")).rejects.toThrow("Some of the values you entered are not valid.");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 500, json: async () => { throw new Error("html"); } }));
    await expect(api("/x")).rejects.toThrow("Something went wrong. Try again.");
  });

  it("signs the person out when the session has ended, but not on the sign-in form", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    vi.stubGlobal("fetch", respond(401, { detail: "Session expired" }));
    await expect(api("/tickets")).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledTimes(1);
    await expect(api("/auth/login", { method: "POST" })).rejects.toBeInstanceOf(ApiError);
    await expect(api("/auth/me")).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledTimes(1);
  });
});

describe("uploadCsv", () => {
  it("sends the file as the raw body with a plain-ASCII file name header", async () => {
    const fetchMock = respond(200, { rows_read: 3 });
    vi.stubGlobal("fetch", fetchMock);
    const file = new File(["a,b\n1,2\n"], "incídent.csv", { type: "text/csv" });
    expect(await uploadCsv("/import/incident", file)).toEqual({ rows_read: 3 });
    const init = fetchMock.mock.calls[0][1];
    expect(init.method).toBe("POST");
    expect(init.body).toBe(file);
    expect(init.headers["Content-Type"]).toBe("text/csv");
    expect(init.headers["X-File-Name"]).toBe("inc_dent.csv");
  });
});
