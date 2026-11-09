// Photos load from /media/ on the app's own domain, unlocked by cookies the API sets with /api/me (valid 6 hours).
// They're renewed every few hours while the app is open (and when you come back to it); if a photo still fails
// to load, renew once and try that photo again.
import { api } from "@/lib/api.js";

let renewing = null;
let renewedAt = Date.now();
const EVERY = 3 * 3600 * 1000;

function renew() {
  renewing ||= api.me().catch(() => null).finally(() => {
    renewedAt = Date.now();
    setTimeout(() => { renewing = null; }, 60000);
  });
  return renewing;
}

export function watchMediaErrors() {
  const due = () => document.visibilityState === "visible" && Date.now() - renewedAt > EVERY;
  setInterval(() => { if (due()) renew(); }, 10 * 60 * 1000);
  document.addEventListener("visibilitychange", () => { if (due()) renew(); });
  document.addEventListener("error", async (e) => {
    const el = e.target;
    if (!(el instanceof HTMLImageElement || el instanceof HTMLVideoElement)) return;
    const src = el.currentSrc || el.src || "";
    if (!src.includes("/media/") || el.dataset.renewed) return;
    el.dataset.renewed = "1";
    await renew();
    el.src = "";
    el.src = src;
  }, true); // errors don't bubble: listen while capturing
}
