import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";

/**
 * Long text that starts folded to a few lines, with a "Show more" button.
 * Short text is shown as it is, with no button.
 */
export default function Collapsible({ text, lines = 6, label = "full text" }: { text: string; lines?: number; label?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const id = useId();
  const [open, setOpen] = useState(false);
  const [long, setLong] = useState(false);

  // Is there more text than fits in the folded height? Measured only while folded.
  function measure() {
    const el = ref.current;
    if (el && !open) setLong(el.scrollHeight > el.clientHeight + 1);
  }
  useLayoutEffect(measure, [text, lines, open]);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  });

  return (
    <div className="collapsible">
      <div
        ref={ref}
        id={id}
        className={open ? "collapsible-text" : "collapsible-text is-folded"}
        style={{ ["--lines" as string]: lines }}
      >
        {text}
      </div>
      {long && (
        <button type="button" className="collapsible-toggle" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
          {open ? `Show less` : `Show ${label}`}
        </button>
      )}
    </div>
  );
}
