// Keep the screen on while something is playing (a slideshow). Released when you leave, and taken again if you
// switch away and come back.
import { onBeforeUnmount, onMounted } from "vue";

export function useWakeLock(active = () => true) {
  let lock = null;
  async function take() {
    if (!active() || document.visibilityState !== "visible") return;
    try {
      lock = await navigator.wakeLock?.request("screen");
    } catch { /* not allowed (battery saver etc.): the screen just dims as usual */ }
  }
  const onVisible = () => { if (document.visibilityState === "visible") take(); };
  onMounted(() => { take(); document.addEventListener("visibilitychange", onVisible); });
  onBeforeUnmount(() => { document.removeEventListener("visibilitychange", onVisible); lock?.release?.(); });
  return { take };
}
