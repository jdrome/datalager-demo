/**
 * SLA figures as this app works them out (app/sla.py on the server holds the targets, in one place).
 * "SLA status" is not the ticket's ServiceNow status; the label always says SLA.
 */
export interface SlaFigures {
  sla_status: string;
  sla_target_hours: number | null;
  sla_hours_used: number | null;
  sla_hours_left: number | null;
  /** "clock": every hour counts. "working": Saturdays and Sundays do not count (P3, P4). Null: no target. */
  target_basis?: "clock" | "working" | null;
  /** False for P4: it has no SLA, so the target is this app's own. */
  client_sla?: boolean | null;
  provisional?: boolean;
  note?: string | null;
}

const KIND: Record<string, string> = { Breached: "breached", "At risk": "risk", "On track": "ok", Met: "met", "Not available": "none" };

export function SlaStatus({ value }: { value: string | null | undefined }) {
  if (!value) return null;
  return <span className={`sla is-${KIND[value] ?? "none"}`}>{value}</span>;
}

/** 0.5 -> "30 min", 6 -> "6 h", 30 -> "1 d 6 h" */
export function hoursText(hours: number): string {
  const h = Math.abs(hours);
  if (h < 1) return `${Math.round(h * 60)} min`;
  if (h < 48) return `${Number(h.toFixed(1))} h`;
  const days = Math.floor(h / 24);
  const rest = Math.round(h - days * 24);
  return rest ? `${days} d ${rest} h` : `${days} d`;
}

/** Hours, even past a day, so "how long is left" is always a number of hours: 66 -> "66 h". */
export function plainHours(hours: number): string {
  const h = Math.abs(hours);
  return h < 1 ? `${Math.round(h * 60)} min` : `${Number(h.toFixed(1))} h`;
}

/** "2 h over" / "66 h left" */
export function leftText(left: number | null | undefined): string {
  if (left === null || left === undefined) return "";
  return left < 0 ? `${plainHours(left)} over` : `${plainHours(left)} left`;
}

/** The target in words: "4 h", "3 working days". `hours` is the target in hours; working days are 24 weekday hours. */
export function targetText(hours: number, basis?: string | null): string {
  if (basis !== "working") return hoursText(hours);
  const days = hours / 24;
  return `${Number.isInteger(days) ? days : Number(days.toFixed(1))} working ${days === 1 ? "day" : "days"}`;
}

/** One line for the ticket page: "6 h used of a 4 h target · 2 h over". */
export function slaLine(s: SlaFigures): string {
  if (s.sla_target_hours === null) return "No target for this priority";
  const target = targetText(s.sla_target_hours, s.target_basis);
  if (s.sla_hours_used === null) return `Target ${target} · not enough dates to measure`;
  const weekdays = s.target_basis === "working" ? " (weekends not counted)" : "";
  return `${plainHours(s.sla_hours_used)} used of a ${target} target · ${leftText(s.sla_hours_left)}${weekdays}`;
}

/** The heading over the SLA on the ticket page. P4 says plainly that it is not a client SLA. */
export function slaHeading(s: SlaFigures): string {
  if (s.client_sla === false) return "SLA (internal target, no client SLA)";
  return s.provisional ? "SLA (provisional target)" : "SLA";
}
