// "Add to home screen": Chrome/Edge/Android offer an install prompt we can trigger from a button;
// iPhone/iPad Safari needs the Share menu. The prompt event fires early, so it's caught at start-up.
import { reactive } from "vue";

const ua = typeof navigator !== "undefined" ? navigator.userAgent : "";
export const install = reactive({
  prompt: null,
  installed: typeof window !== "undefined" && (window.matchMedia?.("(display-mode: standalone)").matches || navigator.standalone === true),
  ios: /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && typeof navigator !== "undefined" && navigator.maxTouchPoints > 1),
});

export function watchInstall() {
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    install.prompt = e;
  });
  window.addEventListener("appinstalled", () => {
    install.installed = true;
    install.prompt = null;
  });
  if (import.meta.env.PROD && "serviceWorker" in navigator) {
    window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
  }
}

export async function promptInstall() {
  const p = install.prompt;
  if (!p) return false;
  install.prompt = null;
  await p.prompt();
  const { outcome } = await p.userChoice;
  if (outcome === "accepted") install.installed = true;
  return outcome === "accepted";
}
