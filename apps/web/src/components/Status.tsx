/**
 * A ticket's status as a pill. The words always show; the colour and the dot only back them up,
 * so the meaning never depends on colour alone.
 */
const DONE = /^(closed|resolved|cancel|complete|fulfil)/i;
const WAITING = /(hold|pending|awaiting|requested)/i;

export function statusKind(value: string): "done" | "waiting" | "active" {
  if (DONE.test(value)) return "done";
  if (WAITING.test(value)) return "waiting";
  return "active";
}

export default function Status({ value }: { value: string | null | undefined }) {
  if (!value) return null;
  return <span className={`status is-${statusKind(value)}`}>{value}</span>;
}
