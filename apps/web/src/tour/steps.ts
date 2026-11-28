import type { PageId, User } from "../api";

/**
 * The guided tour, as plain data. To change the tour, edit this list; no page needs to know about it.
 *
 * Each step belongs to a page. A person only gets the steps for pages their role can open, so the tour
 * is different for each role without any role-specific code. `target` is a CSS selector for the thing to
 * point at; pages mark a few landmarks with a `data-tour` attribute. If the landmark is not on screen
 * (still loading, or removed later), the step is shown in the middle of the screen instead of failing.
 */
export interface TourStep {
  id: string;
  /** The page this step is about. Steps for pages the person cannot open are skipped. */
  page: PageId;
  path: string;
  target?: string;
  title: string;
  body: string;
  /** Only for these roles (default: everyone who can open the page). */
  roles?: string[];
}

const WELCOME: Record<string, string> = {
  project_manager:
    "As a project manager you get the full picture: what needs attention today, the trends behind it, any ticket you want to look up, reports you can schedule, and the AI Assistant. This takes about two minutes.",
  process_excellence:
    "As a process excellence user you are here for the patterns: where time goes, what keeps coming back, and which teams carry the load. This takes about two minutes.",
  team_member:
    "As a team member you use Data Lager to look up tickets and follow their history. This takes about a minute.",
  admin:
    "As an administrator you can see everything, load new data, and decide who may sign in. This takes about two minutes.",
};

const STEPS: TourStep[] = [
  { id: "home-attention", page: "home", path: "/home", target: '[data-tour="home-attention"]',
    title: "Start with what needs attention",
    body: "Home answers one question: what do I need to know right now? This list counts the open work that deserves a look. Click a row to see exactly those tickets." },
  { id: "home-kpis", page: "home", path: "/home", target: '[data-tour="home-kpis"]',
    title: "Compare with the month before",
    body: "These figures cover the last 30 days in the data and show the change from the 30 days before. Green means it moved the right way." },
  { id: "home-customize", page: "home", path: "/home", target: '[data-tour="customize"]',
    title: "Put what matters to you first",
    body: "Customize layout lets you reorder the sections. Drag them, or use the Earlier and Later buttons. Your order is saved to your account." },
  { id: "dash-groups", page: "dashboards", path: "/dashboards", target: '[data-tour="chart-groups"]',
    title: "Explore by ticket type",
    body: "Dashboards is for digging in. Use these buttons to see only the charts about incidents, changes, requests, or all tickets together. Find a chart, on the right, jumps to one by name." },
  { id: "dash-chart", page: "dashboards", path: "/dashboards", target: ".chart-card",
    title: "Every chart answers a question",
    body: "The line under each title says what the chart is for. Time-based charts switch between weekly and monthly. Show table gives the numbers, and the corner button opens a larger view." },
  { id: "reports-build", page: "reports", path: "/reports", target: '[data-tour="report-builder"]',
    title: "Build your own report",
    body: "Three short steps: pick a ticket type, narrow it down, and check the columns. The preview below updates by itself, and Download CSV gives you the file for Excel." },
  { id: "reports-saved", page: "reports", path: "/reports", target: '[data-tour="saved-reports"]',
    title: "Save it and have it sent to you",
    body: "Name a report and save it to reopen later. A saved report can also be emailed to you every day, week or month." },
  { id: "tickets", page: "tickets", path: "/tickets", target: '[data-tour="ticket-filters"]',
    title: "Find any ticket",
    body: "Search by ticket number or by words in the description, and narrow down by type, status or priority. Click a row to open its details, timeline and related tickets. The Find a ticket box in the menu works from every page." },
  { id: "tickets-restricted", page: "tickets", path: "/tickets", target: '[data-tour="ticket-filters"]', roles: ["team_member"],
    title: "A note on what you can see",
    body: "P1 and P2 incidents are limited to specific roles, so they do not appear in your lists or searches. Everything else is here." },
  { id: "ai", page: "ai", path: "/ai", target: '[data-tour="ai-ask"]',
    title: "Ask in plain language",
    body: "Type a question here, or tap a suggested one. The AI Assistant looks things up in the ticket data for you. Each answer shows the steps it took, so you can check where the numbers came from." },
  { id: "import", page: "import", path: "/import", target: ".dropzone",
    title: "Load new data",
    body: "Drop a ServiceNow CSV export here to load it. The app works out which kind of file it is, and every ticket keeps a record of what changed." },
  { id: "settings", page: "settings", path: "/settings", target: '[data-tour="appearance"]',
    title: "Make it yours",
    body: "Settings holds your profile picture, your password and the light or dark mode switch." },
  { id: "learn", page: "learn", path: "/learn", target: '[data-tour="take-tour"]',
    title: "Come back any time",
    body: "The Learn page has a short guide for each part of the app, and this button starts the tour again." },
];

/** The steps for one person: a welcome written for their role, then every step whose page they can open. */
export function stepsFor(user: Pick<User, "role" | "pages" | "landing" | "display_name">): TourStep[] {
  const mine = STEPS.filter((s) => user.pages.includes(s.page) && (!s.roles || s.roles.includes(user.role)));
  const first = user.display_name.split(" ")[0];
  return [
    { id: "welcome", page: user.landing, path: `/${user.landing}`, title: `Welcome, ${first}`,
      body: WELCOME[user.role] ?? "Here is a quick look at the parts of Data Lager you can use." },
    ...mine,
  ];
}
