import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { Usage } from "./AiPage";
import type { AiUsage } from "../api";

afterEach(cleanup);

function usage(daily: Partial<AiUsage["daily"]> = {}, burst: Partial<AiUsage["burst"]> = {}): AiUsage {
  return {
    daily: { percent_used: 25, reached: false, window_hours: 24, available_at: null, ...daily },
    burst: { max_questions: 20, window_minutes: 5, questions_left: 19, ...burst },
  };
}

describe("the AI allowance line", () => {
  it("shows the share the server reported, and never a count of questions left", () => {
    render(<Usage usage={usage()} />);
    expect(screen.getByRole("status").textContent).toBe("25% of your daily allowance used");
    expect(screen.getByRole("progressbar").getAttribute("value")).toBe("25");
    expect(screen.getByRole("status").textContent).not.toMatch(/remaining|prompts|questions left/i);
  });

  it("says when the allowance frees up once it is nearly used", () => {
    render(<Usage usage={usage({ percent_used: 85 })} />);
    expect(screen.getByRole("status").textContent).toContain("85% of your daily allowance used. It frees up 24 hours after each question.");
  });

  it("says the allowance is used up and when asking works again, only when the server knows the time", () => {
    const soon = new Date(Date.now() + 60_000);
    const { unmount } = render(<Usage usage={usage({ percent_used: 100, reached: true, available_at: soon.toISOString() })} />);
    expect(screen.getByRole("status").textContent).toMatch(/^Daily allowance used up\. You can ask again around .+\.$/);
    unmount();
    render(<Usage usage={usage({ percent_used: 100, reached: true })} />);
    expect(screen.getByRole("status").textContent).toBe("Daily allowance used up.");
  });

  it("explains the short pause after many questions in a row", () => {
    render(<Usage usage={usage({}, { questions_left: 0 })} />);
    expect(screen.getByRole("status").textContent).toContain("20 questions in 5 minutes");
  });
});
