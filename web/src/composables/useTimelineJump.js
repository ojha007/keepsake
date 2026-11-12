// Jumping around the timeline: to a month (from the year rail or a month card), then loading newer photos as you
// scroll back up, or going straight back to the newest.
//
//   const jumps = useTimelineJump({ items, months, load, fetchNewer })
//   usePagedItems((cursor) => api.timeline({ before: cursor ?? jumps.before() }))
import { nextTick, ref } from "vue";
import { toastError } from "@/lib/session.js";
import { nextMonth } from "@/lib/periods.js";

const HEADER_PX = 70; // the sticky header

/** Scroll so a month's heading is just under the header. False if it isn't on the page. */
export function scrollToMonth(m) {
  const h = document.querySelector(`.month[data-month="${m}"]`);
  if (!h) return false;
  // headings stick to the top, so one you've scrolled past reports where it's stuck, not where its month starts:
  // measure from the month's first photo instead
  const first = h.nextElementSibling;
  const top = first ? first.getBoundingClientRect().top - h.offsetHeight : h.getBoundingClientRect().top;
  window.scrollTo({ top: Math.max(0, top + window.scrollY - HEADER_PX) });
  return true;
}

export function useTimelineJump({ items, months, load, fetchNewer }) {
  let before; // the timeline starts before this month (after a jump), or at the newest photo
  const jumpedTo = ref(""); // the month jumped to, while newer photos aren't loaded
  const hasNewer = ref(false);
  const loadingNewer = ref(false);

  function reset() {
    before = undefined;
    jumpedTo.value = "";
    hasNewer.value = false;
  }

  async function jump(month) {
    if (items.value.some((it) => it.taken_at.startsWith(month)) && scrollToMonth(month)) return; // already on screen
    before = month === months.value[0]?.[0] ? undefined : nextMonth(month);
    jumpedTo.value = before ? month : "";
    hasNewer.value = Boolean(before);
    await load();
    await nextTick();
    scrollToMonth(items.value[0]?.taken_at.slice(0, 7));
  }

  function backToNewest() {
    reset();
    load();
    window.scrollTo({ top: 0 });
  }

  async function loadNewer() {
    if (loadingNewer.value || !items.value.length) return;
    loadingNewer.value = true;
    const first = items.value[0];
    try {
      const data = await fetchNewer(`${first.taken_at}#${first.id}`);
      const height = document.documentElement.scrollHeight;
      items.value = [...data.items, ...items.value];
      hasNewer.value = data.newer;
      if (!data.newer) jumpedTo.value = "";
      await nextTick();
      window.scrollBy(0, document.documentElement.scrollHeight - height); // keep what you were looking at in place
    } catch (err) {
      toastError(err);
    } finally {
      loadingNewer.value = false;
    }
  }

  return { before: () => before, jumpedTo, hasNewer, loadingNewer, reset, jump, backToNewest, loadNewer };
}
