import { describe, expect, it } from "vitest";
import type { PageId } from "../api";
import { GUIDES } from "../learn/guides";
import { stepsFor } from "./steps";

const person = (role: string, pages: PageId[]) => ({ role, pages, landing: pages[0], display_name: "Pat Example" });
const TEAM: PageId[] = ["tickets", "learn", "settings"];
const PE: PageId[] = ["home", "dashboards", "reports", "tickets", "learn", "settings"];
const ADMIN: PageId[] = ["home", "dashboards", "reports", "tickets", "ai", "import", "learn", "settings"];

describe("the tour follows the person's role", () => {
  it("starts with a welcome on their own first page", () => {
    const [first] = stepsFor(person("team_member", TEAM));
    expect(first.title).toBe("Welcome, Pat");
    expect(first.path).toBe("/tickets");
    expect(first.body).toMatch(/team member/);
  });

  it("never sends anyone to a page they cannot open", () => {
    for (const [role, pages] of [["team_member", TEAM], ["process_excellence", PE], ["admin", ADMIN]] as const) {
      for (const step of stepsFor(person(role, [...pages]))) expect(pages).toContain(step.page);
    }
  });

  it("gives a team member a short tour and tells them about restricted tickets", () => {
    const ids = stepsFor(person("team_member", TEAM)).map((s) => s.id);
    expect(ids).toEqual(["welcome", "tickets", "tickets-restricted", "settings", "learn"]);
  });

  it("shows the AI Assistant and Import only to roles that have them", () => {
    const pe = stepsFor(person("process_excellence", PE)).map((s) => s.id);
    expect(pe).toContain("reports-saved");
    expect(pe).not.toContain("ai");
    expect(pe).not.toContain("tickets-restricted");
    const admin = stepsFor(person("admin", ADMIN)).map((s) => s.id);
    expect(admin).toContain("ai");
    expect(admin).toContain("import");
  });

  it("has a guide for every page", () => {
    for (const page of ADMIN) expect(GUIDES.some((g) => g.page === page)).toBe(true);
  });
});
