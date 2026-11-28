export interface Rect { top: number; left: number; width: number; height: number }

const MARGIN = 12;
const GAP = 12;

/**
 * Where to put the tour card so all of it stays on screen.
 * It goes under the highlighted area if it fits, else above it, else (when the highlight is taller than
 * the room around it, like a whole chat panel) it sits against the bottom of the window.
 */
export function placeCard(box: Rect, card: { width: number; height: number }, view: { width: number; height: number }): { top: number; left: number } {
  const left = Math.max(MARGIN, Math.min(box.left, view.width - card.width - MARGIN));
  const below = box.top + box.height + GAP;
  if (below + card.height + MARGIN <= view.height) return { top: below, left };
  const above = box.top - GAP - card.height;
  if (above >= MARGIN) return { top: above, left };
  return { top: Math.max(MARGIN, view.height - card.height - MARGIN), left };
}
