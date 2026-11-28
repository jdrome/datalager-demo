/** "2026-03-04T15:20:00" -> "Mar 4, 2026, 3:20 PM". Timestamps are shown as stored (no time-zone shift). */
export function when(value: string | null | undefined): string {
  if (!value) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(value);
  if (!m) return value;
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]), Number(m[5]));
  return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function isTimestamp(value: unknown): value is string {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(value);
}

export function words(name: string): string {
  const s = name.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** Names people use, where the column name reads badly. Kept in step with the report column labels. */
const FIELD_LABEL: Record<string, string> = {
  state: "ServiceNow status",
  was_p1: "Was P1",
  kb_article: "KB article",
  sla_flag: "SLA flag",
  sap_impact: "SAP impact",
  sap_transport_required: "SAP transport required",
  item: "Catalog item",
  number: "Ticket number",
};

/** A column name as a label: "opened_at" -> "Opened", "state" -> "Status", "problem_ref" -> "Problem". */
export function fieldLabel(name: string): string {
  if (FIELD_LABEL[name]) return FIELD_LABEL[name];
  return words(name.replace(/_at$/, "").replace(/_ref$/, ""));
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/**
 * Chart labels from the API are "2026-10-05" (a week, labelled by its Monday) or "2026-10" (a month).
 * Anything else (a priority name, "Incidents") is returned untouched.
 * short: "Oct 5" / "Oct 2026"    long: "Week of Oct 5, 2026" / "October 2026"
 */
export function periodLabel(label: string, long = false): string {
  const week = /^(\d{4})-(\d{2})-(\d{2})$/.exec(label);
  if (week) {
    const text = `${MONTHS[Number(week[2]) - 1]} ${Number(week[3])}`;
    return long ? `Week of ${text}, ${week[1]}` : text;
  }
  const month = /^(\d{4})-(\d{2})$/.exec(label);
  if (month) {
    return long ? `${MONTHS_LONG[Number(month[2]) - 1]} ${month[1]}` : `${MONTHS[Number(month[2]) - 1]} ${month[1]}`;
  }
  return label;
}
