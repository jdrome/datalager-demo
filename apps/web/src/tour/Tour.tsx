import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { usePrefs } from "../prefs";
import { placeCard } from "./place";
import { stepsFor } from "./steps";

interface TourState {
  start: () => void;
  running: boolean;
}
const Ctx = createContext<TourState>({ start: () => {}, running: false });
export const useTour = () => useContext(Ctx);

interface Box { top: number; left: number; width: number; height: number }
const PAD = 6;
const FIND_MS = 2500; // how long to wait for a page's landmark to appear before showing the step without it

/**
 * Runs the guided tour. It lives beside the pages, not inside them: it moves to each step's page,
 * looks for the step's landmark by selector, and draws a highlight and a small card over the top.
 */
export function TourProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const { setPref } = usePrefs();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [index, setIndex] = useState<number | null>(null);
  const [box, setBox] = useState<Box | null>(null);
  const [ready, setReady] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number } | null>(null);
  const card = useRef<HTMLDivElement>(null);

  const steps = useMemo(() => (user ? stepsFor(user) : []), [user]);
  const step = index === null ? null : steps[index] ?? null;

  const finish = useCallback(() => {
    setIndex(null);
    setBox(null);
    setPref("tour_seen", true).catch(() => {});
  }, [setPref]);

  const start = useCallback(() => {
    setBox(null);
    setIndex(0);
  }, []);

  // Go to the step's page, then find its landmark (pages load their data first, so keep looking for a moment).
  useEffect(() => {
    if (!step) return;
    if (pathname !== step.path) {
      navigate(step.path);
      return;
    }
    setReady(false);
    setBox(null);
    let stopped = false;
    const began = Date.now();
    function measure(el: Element) {
      const r = el.getBoundingClientRect();
      setBox({ top: r.top - PAD, left: r.left - PAD, width: r.width + PAD * 2, height: r.height + PAD * 2 });
    }
    function look() {
      if (stopped || !step) return;
      const el = step.target ? document.querySelector(step.target) : null;
      if (el) {
        // A tall landmark (a whole chat panel, a big chart) can't be centred; show its top instead.
        const tall = el.getBoundingClientRect().height > window.innerHeight * 0.6;
        el.scrollIntoView?.({ block: tall ? "start" : "center", behavior: "auto" });
        measure(el);
        setReady(true);
      } else if (!step.target || Date.now() - began > FIND_MS) {
        setReady(true);
      } else {
        window.setTimeout(look, 120);
      }
    }
    look();
    function again() {
      const el = step?.target ? document.querySelector(step.target) : null;
      if (el) measure(el);
    }
    window.addEventListener("resize", again);
    window.addEventListener("scroll", again, true);
    return () => {
      stopped = true;
      window.removeEventListener("resize", again);
      window.removeEventListener("scroll", again, true);
    };
  }, [step, pathname, navigate]);

  useLayoutEffect(() => {
    if (ready) card.current?.focus();
  }, [ready, index]);

  useEffect(() => {
    if (index === null) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") finish();
      if (e.key === "ArrowRight") setIndex((i) => (i === null ? i : Math.min(steps.length - 1, i + 1)));
      if (e.key === "ArrowLeft") setIndex((i) => (i === null ? i : Math.max(0, i - 1)));
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, steps.length, finish]);

  const last = index !== null && index === steps.length - 1;
  // The card sits under the landmark, above it, or against the bottom of the window, whichever keeps all of it on screen.
  // On a narrow screen it docks to the bottom instead.
  const narrow = typeof window !== "undefined" && window.innerWidth < 640;
  useLayoutEffect(() => {
    if (!box || narrow || !card.current) { setPos(null); return; }
    const w = Math.min(360, window.innerWidth - 24);
    setPos(placeCard(box, { width: w, height: card.current.offsetHeight }, { width: window.innerWidth, height: window.innerHeight }));
  }, [box, narrow, ready, index]);
  const style: React.CSSProperties = box && !narrow ? (pos ?? { top: 12, left: 12, visibility: "hidden" }) : {};

  return (
    <Ctx.Provider value={{ start, running: index !== null }}>
      {children}
      {step && ready && createPortal(
        <div className="tour" role="dialog" aria-modal="false" aria-labelledby="tour-title" aria-describedby="tour-body">
          {box ? <div className="tour-spot" style={box} /> : <div className="tour-dim" />}
          <div ref={card} tabIndex={-1} className={`tour-card card ${!box || narrow ? (box ? "is-docked" : "is-centred") : ""}`} style={style}>
            <p className="tour-count">Step {index! + 1} of {steps.length}</p>
            <h2 id="tour-title">{step.title}</h2>
            <p id="tour-body">{step.body}</p>
            <div className="tour-actions">
              <button type="button" className="link-btn" onClick={finish}>{last ? "Close" : "Skip the tour"}</button>
              <span>
                {index! > 0 && <button type="button" onClick={() => setIndex(index! - 1)}>Back</button>}{" "}
                {last
                  ? <button type="button" className="primary" onClick={finish}>Finish</button>
                  : <button type="button" className="primary" onClick={() => setIndex(index! + 1)}>Next</button>}
              </span>
            </div>
          </div>
        </div>,
        document.body,
      )}
    </Ctx.Provider>
  );
}
