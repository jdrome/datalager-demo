import { describe, expect, it } from "vitest";
import { isTimestamp, periodLabel, when, words } from "./format";

describe("when", () => {
  it("shows a stored timestamp as written, without shifting time zones", () => {
    expect(when("2026-03-04T15:20:00")).toMatch(/Mar 4, 2026/);
    expect(when("2026-03-04T15:20:00")).toMatch(/3:20\s?PM/);
  });
  it("returns empty text for nothing and leaves unrecognised text alone", () => {
    expect(when(null)).toBe("");
    expect(when(undefined)).toBe("");
    expect(when("not a date")).toBe("not a date");
  });
});

describe("isTimestamp", () => {
  it("recognises ISO timestamps only", () => {
    expect(isTimestamp("2026-03-04T15:20:00")).toBe(true);
    expect(isTimestamp("2026-03-04")).toBe(false);
    expect(isTimestamp(12)).toBe(false);
  });
});

describe("words", () => {
  it("turns column names into readable labels", () => {
    expect(words("assignment_group")).toBe("Assignment group");
    expect(words("state")).toBe("State");
  });
});

describe("periodLabel", () => {
  it("labels weeks and months, short and long", () => {
    expect(periodLabel("2026-10-05")).toBe("Oct 5");
    expect(periodLabel("2026-10-05", true)).toBe("Week of Oct 5, 2026");
    expect(periodLabel("2026-10")).toBe("Oct 2026");
    expect(periodLabel("2026-10", true)).toBe("October 2026");
  });
  it("leaves other labels untouched", () => {
    expect(periodLabel("P1 - Critical")).toBe("P1 - Critical");
  });
});

import { fieldLabel } from "./format";
import { statusKind } from "./components/Status";

describe("fieldLabel", () => {
  it("uses the words people use, the same on every page", () => {
    expect(fieldLabel("state")).toBe("ServiceNow status");
    expect(fieldLabel("opened_at")).toBe("Opened");
    expect(fieldLabel("was_p1")).toBe("Was P1");
    expect(fieldLabel("problem_ref")).toBe("Problem");
    expect(fieldLabel("assignment_group")).toBe("Assignment group");
  });
});

describe("statusKind", () => {
  it("sorts statuses into finished, waiting and active", () => {
    expect(statusKind("Closed Complete")).toBe("done");
    expect(statusKind("Resolved")).toBe("done");
    expect(statusKind("Canceled")).toBe("done");
    expect(statusKind("On Hold")).toBe("waiting");
    expect(statusKind("Pending")).toBe("waiting");
    expect(statusKind("In Progress")).toBe("active");
    expect(statusKind("New")).toBe("active");
  });
});
