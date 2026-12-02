export function formatBytes(bytes: number) {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const index = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  return `${(bytes / 1024 ** index).toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
}

export function formatWhen(value?: string | null) {
  if (!value) return "Not started";
  return `${new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(value))} IST`;
}

export function formatEta(seconds?: number | null) {
  if (!seconds || seconds < 5) return null;
  const minutes = Math.round(seconds / 60);
  if (minutes < 1) return "Under a minute";
  return `About ${minutes} min`;
}

export function statusLabel(status: string) {
  return status.replaceAll("_", " ");
}

export function formatDuration(seconds?: number | null) {
  if (seconds == null) return "—";
  const whole = Math.max(0, Math.round(seconds));
  const minutes = Math.floor(whole / 60);
  const rest = whole % 60;
  if (minutes < 1) return `${rest} sec`;
  return `${minutes} min ${rest} sec`;
}

export function formatUsd(amount?: number | null) {
  if (amount == null) return "—";
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 4 }).format(amount);
}
