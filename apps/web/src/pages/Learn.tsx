import { Link } from "react-router-dom";
import { useAuth } from "../auth";
import { ROLE_LABEL } from "../api";
import { GUIDES } from "../learn/guides";
import { stepsFor } from "../tour/steps";
import { useTour } from "../tour/Tour";

/** Guides for the pages this person can use, and the button that starts the tour. */
export default function Learn() {
  const { user } = useAuth();
  const tour = useTour();
  if (!user) return null;
  const guides = GUIDES.filter((g) => user.pages.includes(g.page));
  const stops = stepsFor(user).length;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Learn</h1>
          <p>Short guides to the parts of the app you can use. Your role: {ROLE_LABEL[user.role] ?? user.role}.</p>
        </div>
      </div>

      <section className="card tour-hero">
        <div>
          <h2>New here? Take the tour</h2>
          <p className="muted">It walks you through the pages you can use, in {stops} short steps. You can stop at any point.</p>
        </div>
        <button type="button" className="primary big-btn" onClick={tour.start} data-tour="take-tour">Take a Tour</button>
      </section>

      <div className="guides">
        {guides.map((g) => (
          <details key={g.id} className="card guide">
            <summary>
              <span>
                <b>{g.title}</b>
                <span className="muted small">{g.summary}</span>
              </span>
              <span className="chev-text" aria-hidden="true">Show</span>
            </summary>
            <ol>
              {g.steps.map((s) => <li key={s}>{s}</li>)}
            </ol>
            {g.note && g.note.roles.includes(user.role) && <p className="notice">{g.note.text}</p>}
            {g.page !== "learn" && <p className="small"><Link to={`/${g.page}`}>Go to this page →</Link></p>}
          </details>
        ))}
      </div>

      <section className="card tour-hero" style={{ marginTop: 16 }}>
        <div>
          <h2>Something confusing, slow or missing?</h2>
          <p className="muted">Tell the team in a short survey. It takes about 5 minutes and every question is optional.</p>
        </div>
        <Link className="btn" to="/feedback">Give feedback</Link>
      </section>
    </>
  );
}
