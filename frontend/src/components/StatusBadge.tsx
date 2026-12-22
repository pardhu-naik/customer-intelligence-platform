import type { HealthResponse } from "../types/api";

interface StatusBadgeProps {
  health: HealthResponse | null;
  offline: boolean;
}

export function StatusBadge({ health, offline }: StatusBadgeProps) {
  if (offline || !health) {
    return (
      <span className="status-badge offline" role="status">
        <span className="status-dot" />
        API Offline
      </span>
    );
  }
  if (health.status === "ok" && health.model_loaded) {
    return (
      <span className="status-badge ok" role="status">
        <span className="status-dot" />
        API Ready ({health.model_version ?? "loaded"})
      </span>
    );
  }
  return (
    <span className="status-badge degraded" role="status">
      <span className="status-dot" />
      Model Degraded
    </span>
  );
}
