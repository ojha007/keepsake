// Search suggestions: people (names and nicknames), media types, years and your recent searches, completing the
// word you're typing, so you can build "me and Mia at the beach 2023" a tap at a time.
import { storage } from "@/lib/storage.js";

const RECENT_KEY = "keepsake.search.recent";
const MAX_RECENT = 8;

export function recentSearches() {
  const v = storage.getJSON(RECENT_KEY);
  return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
}
export function rememberSearch(q) {
  const text = q.trim();
  if (!text) return;
  storage.setJSON(RECENT_KEY, [text, ...recentSearches().filter((x) => x.toLowerCase() !== text.toLowerCase())].slice(0, MAX_RECENT));
}
export function forgetSearches() {
  storage.remove(RECENT_KEY);
}

/**
 * @param text what's in the search box
 * @param sources { people: [{name, aliases}], types: [{id, name}], places: [{name, country}], years: ["2024", ...], recent: ["..."] }
 * @returns [{ kind: "recent" | "person" | "place" | "type" | "year", label, value, icon }]: `value` is the whole search
 */
export function suggest(text, { people = [], types = [], places = [], years = [], recent = [] } = {}, limit = 8) {
  const q = text.replace(/\s+/g, " ").trimStart();
  if (!q.trim()) {
    return [
      ...recent.slice(0, 4).map((r) => ({ kind: "recent", label: r, value: r, icon: "clock" })),
      ...people.filter((p) => p.name).slice(0, 4).map((p) => ({ kind: "person", label: p.name, value: p.name, icon: "person" })),
      ...places.filter((p) => !p.country).slice(0, 2).map((p) => ({ kind: "place", label: p.name, value: p.name, icon: "map" })),
      ...types.slice(0, 3).map((t) => ({ kind: "type", label: t.name, value: t.name.toLowerCase(), icon: `media-${t.id}` })),
    ].slice(0, limit);
  }
  const ending = /\s$/.test(q);
  const words = q.trim().split(" ");
  const word = ending ? "" : words.at(-1).toLowerCase();
  const before = (ending ? words : words.slice(0, -1)).join(" ");
  const complete = (label) => `${before ? `${before} ` : ""}${label}`;
  const typed = new Set(words.map((w) => w.toLowerCase()));
  const starts = (s) => word && s.toLowerCase().split(/\s+/).some((part) => part.startsWith(word)) && !typed.has(s.toLowerCase());

  const out = [];
  for (const r of recent) {
    if (r.toLowerCase().startsWith(q.toLowerCase()) && r.toLowerCase() !== q.trim().toLowerCase()) {
      out.push({ kind: "recent", label: r, value: r, icon: "clock" });
    }
  }
  for (const p of people) {
    const names = [p.name, ...(p.aliases || [])].filter(Boolean);
    const hit = names.find(starts);
    if (hit) out.push({ kind: "person", label: hit, value: complete(hit), icon: "person", hint: hit !== p.name ? p.name : "" });
  }
  for (const p of places) {
    if (starts(p.name)) out.push({ kind: "place", label: p.name, value: complete(p.name), icon: "map" });
  }
  for (const t of types) {
    if (starts(t.name)) out.push({ kind: "type", label: t.name, value: complete(t.name.toLowerCase()), icon: `media-${t.id}` });
  }
  if (/^\d{1,3}$/.test(word)) {
    for (const y of years) if (y.startsWith(word)) out.push({ kind: "year", label: y, value: complete(y), icon: "calendar" });
  }
  const seen = new Set();
  return out.filter((s) => !seen.has(s.value.toLowerCase()) && seen.add(s.value.toLowerCase())).slice(0, limit);
}
