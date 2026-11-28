import { useEffect, useState, type DragEvent, type ReactNode } from "react";

/** Put `ids` in the person's saved order. Saved names that no longer exist are dropped; new ones go at the end. */
export function applyOrder(ids: string[], saved: string[]): string[] {
  const known = new Set(ids);
  const first = saved.filter((id) => known.has(id));
  const placed = new Set(first);
  return [...first, ...ids.filter((id) => !placed.has(id))];
}

/** Move `id` one place earlier (-1) or later (+1) among the cards currently on screen (`visible`). */
export function moveWithin(order: string[], id: string, delta: -1 | 1, visible: string[]): string[] {
  const at = visible.indexOf(id);
  const neighbour = visible[at + delta];
  if (at < 0 || neighbour === undefined) return order;
  const next = order.filter((x) => x !== id);
  const target = next.indexOf(neighbour);
  next.splice(delta < 0 ? target : target + 1, 0, id);
  return next;
}

/** Take `id` out and put it where `target` is (dragging a card onto another). */
export function moveOnto(order: string[], id: string, target: string): string[] {
  if (id === target) return order;
  const from = order.indexOf(id);
  const to = order.indexOf(target);
  if (from < 0 || to < 0) return order;
  const next = order.filter((x) => x !== id);
  next.splice(next.indexOf(target) + (from < to ? 1 : 0), 0, id);
  return next;
}

/**
 * Card order for a page. `ids` is the default order, `saved` the person's own, `save` stores a new one
 * (pass an empty list to go back to the default). Works by drag and drop with a mouse and by the
 * Move buttons with a keyboard or a touch screen.
 */
export function useReorder(ids: string[], saved: string[], save: (order: string[]) => void) {
  const [order, setOrder] = useState(() => applyOrder(ids, saved));
  const [editing, setEditing] = useState(false);
  const [dragging, setDragging] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const idsKey = ids.join("|");
  const savedKey = saved.join("|");
  useEffect(() => setOrder(applyOrder(ids, saved)), [idsKey, savedKey]); // eslint-disable-line react-hooks/exhaustive-deps

  function commit(next: string[]) {
    if (next.join("|") === order.join("|")) return;
    setOrder(next);
    save(next);
  }

  return {
    order,
    editing,
    setEditing,
    customised: order.join("|") !== idsKey,
    move: (id: string, delta: -1 | 1, visible: string[] = order) => commit(moveWithin(order, id, delta, visible)),
    reset: () => {
      setOrder(ids);
      save([]);
    },
    /** Spread onto each card's wrapper. Does nothing unless the page is in "customise" mode. */
    cardProps: (id: string) =>
      editing
        ? {
            draggable: true,
            "data-dragging": dragging === id || undefined,
            "data-drop": (over === id && dragging !== id) || undefined,
            onDragStart: (e: DragEvent) => {
              setDragging(id);
              e.dataTransfer.effectAllowed = "move";
              e.dataTransfer.setData("text/plain", id);
            },
            onDragOver: (e: DragEvent) => {
              if (!dragging) return;
              e.preventDefault();
              if (over !== id) setOver(id);
            },
            onDrop: (e: DragEvent) => {
              e.preventDefault();
              if (dragging) commit(moveOnto(order, dragging, id));
              setDragging(null);
              setOver(null);
            },
            onDragEnd: () => {
              setDragging(null);
              setOver(null);
            },
          }
        : {},
  };
}

/** The strip shown on top of each card while customising: a grip to drag, and Move buttons. */
export function MoveBar({ name, first, last, onMove }: { name: string; first: boolean; last: boolean; onMove: (delta: -1 | 1) => void }) {
  return (
    <div className="move-bar">
      <span className="grip" aria-hidden="true">⠿</span>
      <span className="move-name">{name}</span>
      <button type="button" disabled={first} onClick={() => onMove(-1)} aria-label={`Move ${name} earlier`}>↑ Earlier</button>
      <button type="button" disabled={last} onClick={() => onMove(1)} aria-label={`Move ${name} later`}>↓ Later</button>
    </div>
  );
}

/** The "Customize layout" button and, while customising, the Done and Reset buttons. */
export function ReorderControls({ r, what }: { r: ReturnType<typeof useReorder>; what: string }): ReactNode {
  if (!r.editing) {
    return <button type="button" onClick={() => r.setEditing(true)} data-tour="customize">Customize layout</button>;
  }
  return (
    <div className="reorder-controls">
      <span className="muted small">Drag {what}, or use the Earlier and Later buttons. Your order is saved as you go.</span>
      {r.customised && <button type="button" onClick={r.reset}>Reset to default</button>}
      <button type="button" className="primary" onClick={() => r.setEditing(false)}>Done</button>
    </div>
  );
}
