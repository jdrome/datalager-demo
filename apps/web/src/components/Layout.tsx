import { useEffect, useState, type FormEvent } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { ROLE_LABEL, type PageId } from "../api";
import { APP_NAME, APP_TAGLINE } from "../branding";
import { usePrefs } from "../prefs";
import { TourProvider, useTour } from "../tour/Tour";
import Avatar from "./Avatar";
import { LogoMark, Wordmark } from "./Logo";

export const PAGE_LABEL: Record<PageId, string> = {
  home: "Home",
  dashboards: "Dashboards",
  reports: "Reports",
  tickets: "Tickets",
  ai: "AI Assistant",
  import: "Import",
  learn: "Learn",
  settings: "Settings",
};

// The menu in two groups: the pages people work in, then the ones they visit now and then.
const WORK: PageId[] = ["home", "dashboards", "reports", "tickets", "ai"];
const ICON: Record<PageId, string> = {
  home: "M3 9.5 10 3l7 6.5V17h-4.5v-4.5h-5V17H3z",
  dashboards: "M3 17V10M8 17V4M13 17v-9M17.5 17v-5",
  reports: "M5 2.5h7l3.5 3.5v11.5H5zM12 2.5V6h3.5M7.5 10h5M7.5 13.5h5",
  tickets: "M2.5 7.5a2 2 0 0 0 0 5V15h15v-2.5a2 2 0 0 1 0-5V5h-15zM12 5v10",
  ai: "M10 2.5l1.6 4.4 4.4 1.6-4.4 1.6L10 14.5l-1.6-4.4L4 8.5l4.4-1.6zM15.5 13.5l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7z",
  import: "M10 13V3M6 7l4-4 4 4M3.5 12.5V17h13v-4.5",
  learn: "M10 5.5C8 4 5.5 3.8 2.5 4.2v11c3-.4 5.5-.2 7.5 1.3 2-1.5 4.5-1.7 7.5-1.3v-11C14.5 3.8 12 4 10 5.5zm0 0v11",
  settings: "M3 6h8M15 6h2M3 14h2M9 14h8M13 4v4M7 12v4",
};

function NavIcon({ page }: { page: PageId }) {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={ICON[page]} />
    </svg>
  );
}

const TICKET_NUMBER = /^(INC|CHG|RITM|SCTASK)\d+$/i;

/** Finding a ticket is the most common job, so it is one step from every page: a number opens the ticket, words search. */
function TicketJump() {
  const navigate = useNavigate();
  const [text, setText] = useState("");
  function submit(e: FormEvent) {
    e.preventDefault();
    const q = text.trim();
    if (!q) return;
    navigate(TICKET_NUMBER.test(q) ? `/tickets/${q.toUpperCase()}` : `/tickets?q=${encodeURIComponent(q)}`);
    setText("");
  }
  return (
    <form className="jump" role="search" onSubmit={submit}>
      <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
        <circle cx="8.5" cy="8.5" r="5.5" /><path d="m13 13 4.5 4.5" />
      </svg>
      <input
        type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Find a ticket"
        aria-label="Find a ticket by number or keyword" enterKeyHint="search"
      />
    </form>
  );
}

/** Shown once to someone who has never taken the tour. "Not now" is remembered, so it does not nag. */
function TourOffer() {
  const { prefs, loaded, setPref } = usePrefs();
  const tour = useTour();
  if (!loaded || prefs.tour_seen || tour.running) return null;
  return (
    <div className="tour-offer" role="status">
      <span><b>New to {APP_NAME}?</b> A short tour shows you around.</span>
      <span className="tour-offer-actions">
        <button type="button" className="primary" onClick={tour.start}>Take the tour</button>
        <button type="button" onClick={() => setPref("tour_seen", true).catch(() => {})}>Not now</button>
      </span>
    </div>
  );
}

export default function Layout() {
  const { user, logout } = useAuth();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false); // the menu, on small screens

  useEffect(() => setOpen(false), [pathname]); // choosing a page closes the menu
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  if (!user) return null;
  return (
    <TourProvider>
      <a className="skip-link" href="#main">Skip to content</a>
      <div className={open ? "shell menu-open" : "shell"}>
        <aside className="side">
          <div className="side-top">
            {/* Clicking the logo goes to the person's own first page (Home for most roles). */}
            <Link className="brand" to={`/${user.landing}`} aria-label={`${APP_NAME}: go to your home page`}>
              <LogoMark />
              <div>
                <Wordmark />
                <span className="brand-sub">{APP_TAGLINE}</span>
              </div>
            </Link>
            <button
              type="button" className="menu-btn" aria-expanded={open} aria-controls="main-menu"
              aria-label={open ? "Close menu" : "Open menu"} onClick={() => setOpen(!open)}
            >
              <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
                {open ? <path d="M5 5l10 10M15 5L5 15" /> : <path d="M3 5.5h14M3 10h14M3 14.5h14" />}
              </svg>
              <span>Menu</span>
            </button>
          </div>
          <div className="side-body" id="main-menu">
            {user.pages.includes("tickets") && <TicketJump />}
            <nav className="nav" aria-label="Main">
              {[user.pages.filter((p) => WORK.includes(p)), user.pages.filter((p) => !WORK.includes(p))].map((group, i) => group.length > 0 && (
                <div key={i} className="nav-group">
                  {group.map((p) => (
                    <NavLink key={p} to={`/${p}`} data-tour={`nav-${p}`}>
                      <NavIcon page={p} />
                      {PAGE_LABEL[p]}
                    </NavLink>
                  ))}
                  {i === 1 && !user.public_demo && (
                    <NavLink to="/feedback">
                      <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                        <path d="M3 4h14v9.5H9l-4 3.5v-3.5H3zM6.5 7.5h7M6.5 10.5h4.5" />
                      </svg>
                      Give feedback
                    </NavLink>
                  )}
                </div>
              ))}
            </nav>
            <div className="who">
              <div className="who-id">
                <Avatar user={user} size={36} />
                <div>
                  <b>{user.display_name}</b>
                  {ROLE_LABEL[user.role] ?? user.role}
                </div>
              </div>
              {user.public_demo ? <span className="who-demo">Public demo</span> : <button onClick={logout}>Sign out</button>}
            </div>
          </div>
        </aside>
        {open && <div className="menu-back" onClick={() => setOpen(false)} aria-hidden="true" />}
        <main className="main" id="main" tabIndex={-1}>
          {user.public_demo && (
            <div className="demo-banner" role="note">
              <b>Public demo.</b> Every ticket, name and number here is invented. No real data is used, and nothing you do is saved.
            </div>
          )}
          <TourOffer />
          <Outlet />
        </main>
      </div>
    </TourProvider>
  );
}
