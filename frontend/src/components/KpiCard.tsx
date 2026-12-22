interface KpiCardProps {
  label: string;
  value: string;
  note?: string;
}

export function KpiCard({ label, value, note }: KpiCardProps) {
  return (
    <div className="card">
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}</div>
      {note && <div className="kpi-note">{note}</div>}
    </div>
  );
}
