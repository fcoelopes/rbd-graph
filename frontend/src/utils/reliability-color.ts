export function reliabilityColor(value?: number | null) {
  if (value == null || Number.isNaN(value)) return "var(--border)";
  if (value >= 0.9) return "var(--success)";
  if (value >= 0.7) return "var(--warning)";
  return "var(--danger)";
}
