// Like Apple Photos, the library has four views: Years and Months (photo cards; tap one to go a level deeper),
// Days (the grid by day) and All Photos (the grid by month). The choice is remembered on this device.
//
//   const views = usePhotoViews({ months, covers, searching, jump })
import { computed, nextTick, ref, watch } from "vue";
import { toMonthsByYear, toYears } from "@/lib/periods.js";
import { storage } from "@/lib/storage.js";

export const VIEWS = [["years", "Years"], ["months", "Months"], ["days", "Days"], ["all", "All Photos"]];
const KEY = "keepsake.photos.view";
const CARDS = ["years", "months"];

export function usePhotoViews({ months, covers, searching, jump }) {
  const saved = storage.get(KEY);
  const view = ref(VIEWS.some(([v]) => v === saved) ? saved : "all");
  let gridView = view.value === "days" ? "days" : "all"; // where tapping a month card goes
  watch(view, (v) => {
    storage.set(KEY, v);
    if (!CARDS.includes(v)) gridView = v;
  });

  const cards = computed(() => !searching.value && CARDS.includes(view.value));
  const years = computed(() => toYears(months.value, covers.value));
  const monthsByYear = computed(() => toMonthsByYear(months.value, covers.value));
  const groupBy = computed(() => (searching.value ? "none" : view.value === "days" ? "day" : "month"));

  async function pickYear(year) {
    view.value = "months";
    await nextTick();
    const h = document.querySelector(`[data-year="${year}"]`);
    if (h) window.scrollTo({ top: h.getBoundingClientRect().top + window.scrollY - 70 });
  }
  async function pickMonth(month) {
    view.value = gridView;
    await nextTick();
    jump(month);
  }

  return { view, cards, years, monthsByYear, groupBy, pickYear, pickMonth };
}
