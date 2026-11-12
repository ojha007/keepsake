// Years and months of the library, for the Years / Months views (like Apple Photos), from the server's
// per-month counts and covers (GET /api/timeline/months?covers=1).

const monthName = (key) => new Date(`${key}-15T00:00:00Z`).toLocaleDateString(undefined, { month: "long", timeZone: "UTC" });

/** [{ key: "2024", count, cover }] newest first. A year's cover is the cover of its busiest month. */
export function toYears(months, covers = {}) {
  const years = new Map();
  for (const [key, count] of months) {
    const y = key.slice(0, 4);
    const year = years.get(y) || { key: y, label: y, count: 0, cover: null, best: -1 };
    year.count += count;
    if (covers[key] && count > year.best) Object.assign(year, { cover: covers[key], best: count });
    years.set(y, year);
  }
  return [...years.values()].map(({ best, ...y }) => y); // eslint-disable-line no-unused-vars
}

/** [{ year: "2024", months: [{ key: "2024-10", label: "October", count, cover }] }] newest first. */
export function toMonthsByYear(months, covers = {}) {
  const out = [];
  for (const [key, count] of months) {
    const year = key.slice(0, 4);
    if (!out.length || out.at(-1).year !== year) out.push({ year, months: [] });
    out.at(-1).months.push({ key, label: monthName(key), count, cover: covers[key] || null });
  }
  return out;
}

/** "2024-12" -> "2025-01" */
export function nextMonth(m) {
  const [y, mo] = m.split("-").map(Number);
  return mo === 12 ? `${y + 1}-01` : `${y}-${String(mo + 1).padStart(2, "0")}`;
}
