// A ref that follows a CSS media query, e.g. useMediaQuery("(min-width: 900px)").
import { onBeforeUnmount, onMounted, ref } from "vue";

export function useMediaQuery(query) {
  const mql = typeof window !== "undefined" ? window.matchMedia?.(query) : null;
  const matches = ref(Boolean(mql?.matches));
  const update = (e) => { matches.value = e.matches; };
  onMounted(() => mql?.addEventListener?.("change", update));
  onBeforeUnmount(() => mql?.removeEventListener?.("change", update));
  return matches;
}
