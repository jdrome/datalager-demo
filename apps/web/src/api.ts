// One small wrapper around fetch. Every call goes to /api on the same origin;
// the sign-in cookie is sent automatically.

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

let onUnauthorized: () => void = () => {};
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn;
}

async function errorMessage(res: Response): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) return "Some of the values you entered are not valid.";
  } catch {
    /* not JSON */
  }
  return "Something went wrong. Try again.";
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`/api${path}`, {
    credentials: "same-origin",
    ...init,
    headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
  });
  if (!res.ok) {
    // A 401 anywhere except the sign-in form means the session ended.
    if (res.status === 401 && !path.startsWith("/auth/login") && !path.startsWith("/auth/me") && !path.startsWith("/auth/public-demo")) {
      onUnauthorized();
    }
    throw new ApiError(res.status, await errorMessage(res));
  }
  return res.json() as Promise<T>;
}

export function query(params: Record<string, string | number | undefined | null>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && String(v) !== "") p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

// ---- types that mirror the API responses ----

export type PageId = "home" | "dashboards" | "reports" | "tickets" | "ai" | "import" | "learn" | "settings";

export interface User {
  username: string;
  display_name: string;
  role: string;
  pages: PageId[];
  landing: PageId;
  /** Changes whenever the profile picture does; null when the person has none. */
  avatar_version: number | null;
  /** True on the public portfolio demo: nobody signs in, every ticket is invented, nothing can be saved. */
  public_demo?: boolean;
}

export interface ChartData {
  id: string;
  title: string;
  chart: "line" | "bar" | "pie" | "grouped_bar" | "stacked_bar" | "scatter";
  unit: string;
  labels: string[];
  series: { name: string; values: number[] }[];
  /** Only on the time-based charts: what the labels are (weeks or months). Its presence shows the Week / Month toggle. */
  granularity?: "week" | "month";
  /** Which part of the data the chart is about: "Incidents", "Changes", "Requests" or "All tickets". */
  group?: string;
  /** The business question the chart answers, shown under its title. */
  question?: string;
  /** One plain sentence under the chart (how to read it, or what the numbers show). */
  note?: string;
  /** Scatter charts only. */
  points?: { label: string; x: number; y: number }[];
  x_label?: string;
  y_label?: string;
  fit?: { slope: number; intercept: number; r: number; n: number; significant: boolean } | null;
}

export interface AttentionItem {
  id: string;
  label: string;
  count: number;
  level: "high" | "medium" | "low";
  hint: string;
  /** A Tickets page search that lists exactly these tickets, when one exists. */
  link: Record<string, string> | null;
}

export interface Kpi {
  id: string;
  label: string;
  unit: string;
  value: number | null;
  previous: number | null;
  change_pct: number | null;
  better: "up" | "down";
}

export interface RecentEvent {
  ticket_number: string;
  ticket_type: string;
  event_at: string;
  event_type: string;
  short_description: string | null;
  state: string | null;
  priority: string | null;
}

export interface HomeSummary {
  as_of: string | null;
  window_days: number;
  sections: string[];
  order: string[];
  tiles: Tile[];
  attention: AttentionItem[];
  kpis: Kpi[];
  trend: ChartData;
  workload: ChartData;
  recent: RecentEvent[];
}

export interface Tile {
  id: string;
  label: string;
  open: number;
  total: number;
  open_means: string;
}

export interface TicketRow {
  ticket_number: string;
  ticket_type: string;
  short_description: string | null;
  state: string | null;
  priority: string | null;
  assignment_group: string | null;
  assigned_to: string | null;
  opened_at: string | null;
  /** This app's own collaboration status label. Never the ServiceNow status (that is `state`). */
  collaboration_status: string;
}

export const ROLE_LABEL: Record<string, string> = {
  project_manager: "Project manager",
  process_excellence: "Process excellence",
  team_member: "Team member",
  admin: "Administrator",
};

// ---- AI assistant ----
/** The limits this app puts on one person's questions, and how much is used. Counted by the app itself. */
export interface AiUsage {
  daily: { percent_used: number; reached: boolean; window_hours: number; available_at: string | null };
  burst: { max_questions: number; window_minutes: number; questions_left: number };
}

export interface AiStatus {
  enabled: boolean;
  provider: string;
  model: string;
  ticket_text_shared: boolean;
  data_source: "demo";
  link_tickets: boolean;
  history_days: number;
  max_prompts: number;
  max_question_chars: number;
  usage: AiUsage | null;
  reason: string | null;
}

export interface AiPrompt {
  id: number;
  text: string;
}

export interface AiHistory {
  days: number;
  messages: { role: "user" | "assistant"; text: string; steps: AiStep[] }[];
}

export interface AiStep {
  tool: string;
  arguments: Record<string, unknown>;
  summary: string;
  error: boolean;
}

export interface AiAnswer {
  answer: string;
  steps: AiStep[];
  model: string;
  tokens: number;
  usage: AiUsage;
}

/** Where a person's own profile picture is served from. The version makes the browser refetch after a change. */
export function avatarSrc(user: Pick<User, "avatar_version">): string | null {
  return user.avatar_version ? `/api/profile/avatar?v=${user.avatar_version}` : null;
}

/** Send a CSV file as the request body (used by the admin Import page). Same error handling as api(). */
export async function uploadCsv<T>(path: string, file: File): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "text/csv",
      // Header values must be plain ASCII.
      "X-File-Name": file.name.replace(/[^\x20-\x7e]/g, "_"),
    },
    body: file,
  });
  if (!res.ok) {
    if (res.status === 401) onUnauthorized();
    throw new ApiError(res.status, await errorMessage(res));
  }
  return res.json() as Promise<T>;
}
