import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { LOGO_COLORS, LogoMark, Wordmark } from "./Logo";
// The favicon file itself, as text (Vite's "?raw" import).
import favicon from "../../public/favicon.svg?raw";

afterEach(cleanup);
const PALETTE = Object.values(LOGO_COLORS);

function fills(markup: string): string[] {
  return [...markup.matchAll(/(?:fill|stroke)="(#[0-9a-fA-F]{3,6})"/g)].map((m) => m[1].toLowerCase());
}

describe("the logo uses the app's palette", () => {
  it("draws amber beer with a brand-orange band, a cream label and navy bars", () => {
    const { container } = render(<LogoMark />);
    const used = new Set(fills(container.innerHTML));
    for (const colour of [LOGO_COLORS.amber, LOGO_COLORS.orange, LOGO_COLORS.cream, LOGO_COLORS.navy]) expect(used).toContain(colour);
    // no gold beer, no blue bar, and nothing from the old amber-and-charcoal set
    for (const old of ["#f4bd01", "#399dc9", "#f8b229", "#d28f08", "#14202b", "#111d27"]) expect(used).not.toContain(old);
  });

  it("makes every chart bar the same navy", () => {
    const { container } = render(<LogoMark />);
    const bars = [...container.querySelectorAll(".logo-bar")].map((b) => b.getAttribute("fill"));
    expect(bars).toEqual([LOGO_COLORS.navy, LOGO_COLORS.navy, LOGO_COLORS.navy, LOGO_COLORS.navy]);
  });

  it("colours \"Lager\" in the name the same amber as the beer", () => {
    const { container } = render(<Wordmark />);
    expect(container.querySelector<HTMLElement>(".wm-lager")?.style.color).toBe("rgb(248, 158, 25)"); // #f89e19, the beer
  });

  it("keeps the beer amber and the neck band brand orange", () => {
    const { container } = render(<LogoMark />);
    expect(container.querySelector("svg > path[d^='M82 66']")?.getAttribute("fill")).toBe(LOGO_COLORS.amber);
    expect(container.querySelector("rect[y='58']")?.getAttribute("fill")).toBe(LOGO_COLORS.orange);
    expect(LOGO_COLORS.amber).not.toBe(LOGO_COLORS.orange);
  });

  it("keeps the favicon in the same colours as the logo", () => {
    const used = fills(favicon);
    expect(used.length).toBeGreaterThan(5);
    for (const colour of used) expect(PALETTE).toContain(colour);
    for (const colour of [LOGO_COLORS.navy, LOGO_COLORS.amber, LOGO_COLORS.orange, LOGO_COLORS.cream]) expect(used).toContain(colour);
  });
});
