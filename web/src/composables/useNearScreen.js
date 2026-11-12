// Which sections of a long list are near the screen, so far-away ones can be swapped for an empty block of the
// same height (their photos leave the page and the browser stays quick, however far you scroll).
//
//   const near = useNearScreen()                  <section :ref="(el) => near.track(el, key)">
//   near.shows(key)  render it?                   near.height(key)  its last measured height (for the placeholder)
//
// A section is always rendered until it has been measured once, so placeholders are never guessed.
import { onBeforeUnmount, reactive } from "vue";

export function useNearScreen({ margin = "1600px 0px" } = {}) {
  const near = reactive(new Set());
  const heights = reactive(new Map());
  const keyOf = new WeakMap();
  const tracked = new Map(); // key -> element
  const supported = typeof IntersectionObserver !== "undefined" && typeof ResizeObserver !== "undefined";

  const io = !supported ? null : new IntersectionObserver((entries) => {
    for (const e of entries) {
      const key = keyOf.get(e.target);
      if (key === undefined) continue;
      if (e.isIntersecting) near.add(key);
      else near.delete(key);
    }
  }, { rootMargin: margin });
  const ro = !supported ? null : new ResizeObserver((entries) => {
    for (const e of entries) {
      const key = keyOf.get(e.target);
      // real sections only (a placeholder just repeats the height we gave it)
      if (key !== undefined && !e.target.classList.contains("placeholder") && e.contentRect.height > 0) {
        heights.set(key, e.contentRect.height);
      }
    }
  });

  function track(el, key) {
    const old = tracked.get(key);
    if (old === el) return;
    if (old) { io?.unobserve(old); ro?.unobserve(old); }
    if (!el) { tracked.delete(key); return; }
    tracked.set(key, el);
    keyOf.set(el, key);
    io?.observe(el);
    ro?.observe(el);
  }
  const shows = (key) => !supported || near.has(key) || !heights.has(key);
  const height = (key) => heights.get(key) || 0;
  /** Forget measurements (e.g. the layout or photo size changed); sections re-measure as they come near. */
  const remeasure = () => heights.clear();

  onBeforeUnmount(() => { io?.disconnect(); ro?.disconnect(); });
  return { track, shows, height, remeasure };
}
