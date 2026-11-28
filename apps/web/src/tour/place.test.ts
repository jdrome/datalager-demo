import { describe, expect, it } from "vitest";
import { placeCard } from "./place";

const view = { width: 1440, height: 800 };
const card = { width: 360, height: 220 };
const fits = (p: { top: number; left: number }) =>
  p.top >= 12 && p.left >= 12 && p.top + card.height <= view.height - 12 && p.left + card.width <= view.width - 12;

describe("placeCard", () => {
  it("goes under a small landmark", () => {
    const p = placeCard({ top: 100, left: 200, width: 300, height: 80 }, card, view);
    expect(p.top).toBe(192);
    expect(fits(p)).toBe(true);
  });
  it("goes above a landmark near the bottom", () => {
    const p = placeCard({ top: 600, left: 200, width: 300, height: 120 }, card, view);
    expect(p.top).toBe(600 - 12 - 220);
    expect(fits(p)).toBe(true);
  });
  it("stays on screen when the landmark fills the window (the AI chat panel)", () => {
    const p = placeCard({ top: 130, left: 500, width: 1800, height: 1200 }, card, view);
    expect(fits(p)).toBe(true);
  });
  it("stays on screen when the landmark starts above the window", () => {
    const p = placeCard({ top: -300, left: 20, width: 900, height: 1000 }, card, view);
    expect(fits(p)).toBe(true);
  });
  it("keeps the card inside the right edge", () => {
    const p = placeCard({ top: 100, left: 1400, width: 200, height: 50 }, card, view);
    expect(p.left + card.width).toBeLessThanOrEqual(view.width - 12);
  });
});
