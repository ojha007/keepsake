// Display helpers.
export function formatDate(iso, opts = { day: "numeric", month: "short", year: "numeric" }) {
  return new Date(iso).toLocaleDateString(undefined, opts);
}

export function formatLongDate(iso) {
  return formatDate(iso, { weekday: "short", day: "numeric", month: "long", year: "numeric" });
}

/** "Apr 2 – 5, 2024", "Mar 30 – Apr 5, 2024", or one day: "Apr 2, 2024" (in the browser's own words). */
export function formatSpan(startIso, endIso) {
  const a = new Date(startIso);
  const b = new Date(endIso);
  try {
    return new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" }).formatRange(a, b);
  } catch {
    return a.toDateString() === b.toDateString() ? formatDate(startIso) : `${formatDate(startIso)} – ${formatDate(endIso)}`;
  }
}

/** Whole days from the first to the last photo, counting both: "4 days". */
export function daysBetween(startIso, endIso) {
  const day = (iso) => Math.floor(new Date(iso).getTime() / 86400000);
  return day(endIso) - day(startIso) + 1;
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

const pad = (n) => String(n).padStart(2, "0");
const localDay = (iso) => {
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};

const GROUPINGS = {
  month: { key: (iso) => iso.slice(0, 7), label: (iso) => formatMonth(iso) },
  day: { key: localDay, label: (iso) => formatDate(iso, { weekday: "long", day: "numeric", month: "long", year: "numeric" }) },
};

/** Split items (newest first) into sections by "month" or "day", keeping their order. Each section knows its
 *  month (`month`, for the year rail) and how many photos it has. "none" gives one unlabelled section. */
export function groupItems(items, by = "none") {
  const g = GROUPINGS[by];
  if (!g) return [{ key: "all", label: "", month: "", entries: items.map((item, index) => ({ item, index })) }];
  const groups = [];
  for (const [index, item] of items.entries()) {
    const key = g.key(item.taken_at);
    if (!groups.length || groups.at(-1).key !== key) {
      groups.push({ key, label: g.label(item.taken_at), month: item.taken_at.slice(0, 7), entries: [] });
    }
    groups.at(-1).entries.push({ item, index });
  }
  return groups;
}

/** Split items into month sections, newest first, preserving order. */
export const groupByMonth = (items) => groupItems(items, "month");

export const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
