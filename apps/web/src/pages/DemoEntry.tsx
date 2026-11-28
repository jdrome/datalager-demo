import { useEffect, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { ApiError } from "../api";
import { useAuth } from "../auth";
import Logo from "../components/Logo";
import { APP_NAME } from "../branding";

type Phase = "working" | "ended" | "invalid" | "busy" | "failed";

// The pass is the part after the "#" in the QR link, which browsers never send to a server. It is read once and
// removed from the address bar at once. A module-level promise makes sure a double render sends it only once.
let attempt: Promise<void> | null = null;

/** Where the QR code lands. Trades the pass for a normal, view-only session, or explains plainly why it cannot. */
export default function DemoEntry() {
  const { user, passSignIn } = useAuth();
  const [phase, setPhase] = useState<Phase>("working");
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (!attempt) {
      const fragment = window.location.hash.replace(/^#/, "");
      const pass = fragment.startsWith("pass=") ? fragment.slice(5) : fragment;
      window.history.replaceState(null, "", window.location.pathname);
      attempt = pass
        ? passSignIn(pass).then(
            () => setDone(true),
            (err) => {
              const status = err instanceof ApiError ? err.status : 0;
              setPhase(status === 410 ? "ended" : status === 403 ? "invalid" : status === 429 ? "busy" : "failed");
            },
          )
        : Promise.resolve().then(() => setPhase("invalid"));
    }
    attempt.then(() => setDone(true), () => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (done && user) return <Navigate to={`/${user.landing}`} replace />;

  const text: Record<Exclude<Phase, "working">, { title: string; body: string }> = {
    ended: { title: "This presentation access has ended", body: "The temporary link for the presentation is no longer active. You can still sign in with your own account." },
    invalid: { title: "This access link does not work", body: "Scan the code again, or sign in with your own account." },
    busy: { title: "Too many attempts", body: "Wait a few minutes, then scan the code again." },
    failed: { title: "DataLager could not open right now", body: "Check your connection and scan the code again, or sign in with your own account." },
  };

  return (
    <div className="login">
      <section className="login-art">
        <Logo animate />
      </section>
      <section className="login-form">
        <div className="demo-entry" role="status" aria-live="polite">
          {phase === "working" ? (
            <>
              <h1>Opening {APP_NAME}…</h1>
              <p className="muted">Setting up temporary presentation access.</p>
            </>
          ) : (
            <>
              <h1>{text[phase].title}</h1>
              <p>{text[phase].body}</p>
              <Link className="primary" to="/login">Go to sign in</Link>
            </>
          )}
        </div>
      </section>
    </div>
  );
}
