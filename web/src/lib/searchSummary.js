// The line under the search box: what a search was understood as. "12 results · Mia + Sam · “beach” · 2023"
import { plural } from "@/lib/format.js";

export function searchSummary(parsed, count) {
  if (!parsed) return "";
  const parts = [];
  if (parsed.people?.length) parts.push(parsed.people.join(" + "));
  if (parsed.place) parts.push(`in ${parsed.place}`);
  if (parsed.text) parts.push(`“${parsed.text}”`);
  if (parsed.year) parts.push(String(parsed.year));
  if (parsed.videos_only) parts.push("videos");
  if (parsed.collection) parts.push(parsed.collection.toLowerCase());
  return [plural(count, "result"), ...parts].join(" · ");
}
