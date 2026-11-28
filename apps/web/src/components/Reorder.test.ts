import { describe, expect, it } from "vitest";
import { applyOrder, moveOnto, moveWithin } from "./Reorder";

describe("card order", () => {
  it("uses the saved order, drops cards that no longer exist and adds new ones at the end", () => {
    expect(applyOrder(["a", "b", "c", "d"], ["c", "gone", "a"])).toEqual(["c", "a", "b", "d"]);
    expect(applyOrder(["a", "b"], [])).toEqual(["a", "b"]);
  });

  it("moves a card one place earlier or later", () => {
    expect(moveWithin(["a", "b", "c"], "c", -1, ["a", "b", "c"])).toEqual(["a", "c", "b"]);
    expect(moveWithin(["a", "b", "c"], "a", 1, ["a", "b", "c"])).toEqual(["b", "a", "c"]);
    expect(moveWithin(["a", "b", "c"], "a", -1, ["a", "b", "c"])).toEqual(["a", "b", "c"]); // already first
  });

  it("moves past hidden cards when only one group is on screen", () => {
    // b and c are hidden by the group filter: moving d earlier puts it before a, the card it visibly follows
    expect(moveWithin(["a", "b", "c", "d"], "d", -1, ["a", "d"])).toEqual(["d", "a", "b", "c"]);
  });

  it("drops a dragged card where the target card is", () => {
    expect(moveOnto(["a", "b", "c", "d"], "d", "a")).toEqual(["d", "a", "b", "c"]);
    expect(moveOnto(["a", "b", "c", "d"], "a", "c")).toEqual(["b", "c", "a", "d"]);
    expect(moveOnto(["a", "b"], "a", "a")).toEqual(["a", "b"]);
  });
});
