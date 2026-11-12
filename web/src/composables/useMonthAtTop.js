// Which month is at the top of the screen while you scroll the grid (for the year rail's marker).
//   const current = useMonthAtTop(items)   // "2024-04"
import { onBeforeUnmount, onMounted, ref, watch } from "vue";

const TOP_PX = 140; // a month heading above this line has been scrolled to

export function useMonthAtTop(items) {
  const current = ref("");
  let raf = 0;
  function measure() {
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(() => {
      let m = "";
      for (const h of document.querySelectorAll(".month[data-month]")) {
        if (h.getBoundingClientRect().top < TOP_PX) m = h.dataset.month;
        else break;
      }
      current.value = m || items.value[0]?.taken_at.slice(0, 7) || "";
    });
  }
  onMounted(() => window.addEventListener("scroll", measure, { passive: true }));
  onBeforeUnmount(() => {
    window.removeEventListener("scroll", measure);
    cancelAnimationFrame(raf);
  });
  watch(items, measure);
  return current;
}
