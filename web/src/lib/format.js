// Display helpers.
export function formatDate(iso, opts = { day: "numeric", month: "short", year: "numeric" }) {
  return new Date(iso).toLocaleDateString(undefined, opts);
}

export function formatLongDate(iso) {
  return formatDate(iso, { weekday: "short", day: "numeric", month: "long", year: "numeric" });
}

export function formatTime(iso) {
  return new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

export function formatMonth(iso) {
  return formatDate(iso, { month: "long", year: "numeric" });
}

export function formatDuration(seconds) {
  if (seconds == null) return "";
  const s = Math.round(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export function formatBytes(bytes) {
  if (bytes == null) return "";
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(1)} GB`;
  if (bytes >= 1e6) return `${(bytes / 1e6).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1e3))} KB`;
}

/** Split items into month sections, newest first, preserving order. */
export function groupByMonth(items) {
  const groups = [];
  for (const [index, item] of items.entries()) {
    const key = item.taken_at.slice(0, 7);
    if (!groups.length || groups.at(-1).key !== key) groups.push({ key, label: formatMonth(item.taken_at), entries: [] });
    groups.at(-1).entries.push({ item, index });
  }
  return groups;
}

export const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
