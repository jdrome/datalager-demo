export default function Priority({ value }: { value: string | null }) {
  if (!value) return null;
  const cls = value.startsWith("P1") ? "p1" : value.startsWith("P2") ? "p2" : "";
  return <span className={`badge ${cls}`}>{value}</span>;
}
