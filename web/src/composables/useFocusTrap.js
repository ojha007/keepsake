// Keyboard focus for a dialog (the viewer, the slideshow, a modal): it moves into the dialog when it opens, Tab and
// Shift+Tab go round inside it instead of wandering to the page behind, and it goes back where it was on close.
//
//   const root = ref(null); useFocusTrap(root)    <div ref="root" tabindex="-1" role="dialog" ...>
import { nextTick, onBeforeUnmount, onMounted } from "vue";

const FOCUSABLE = "a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), " +
  "video[controls], [tabindex]:not([tabindex='-1'])";

const shown = (e) => !e.closest("[hidden], [inert], [aria-hidden='true']") && getComputedStyle(e).display !== "none"
  && getComputedStyle(e).visibility !== "hidden";

/** What Tab can reach inside root, in order. */
export function focusables(root) {
  return [...root.querySelectorAll(FOCUSABLE)].filter(shown);
}

export function useFocusTrap(root, { initial = null } = {}) {
  let before = null; // where focus was: it goes back there on close
  let outer = null;  // the dialog this one opened in, if any: focus goes there if `before` is gone (a closed menu)
  function onKey(e) {
    if (e.key !== "Tab" || !root.value) return;
    const owner = document.activeElement?.closest?.('[role="dialog"]');
    if (owner && owner !== root.value && root.value.contains(owner)) return; // a dialog inside this one has it
    const list = focusables(root.value);
    if (!list.length) {
      e.preventDefault();
      return;
    }
    const first = list[0];
    const last = list[list.length - 1];
    const inside = root.value.contains(document.activeElement);
    if (e.shiftKey && (document.activeElement === first || !inside)) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && (document.activeElement === last || !inside)) {
      e.preventDefault();
      first.focus();
    }
  }
  onMounted(async () => {
    before = document.activeElement;
    outer = root.value?.parentElement?.closest('[role="dialog"]') || null;
    document.addEventListener("keydown", onKey);
    await nextTick();
    const target = (initial && root.value?.querySelector(initial)) || root.value;
    target?.focus({ preventScroll: true });
  });
  onBeforeUnmount(() => {
    document.removeEventListener("keydown", onKey);
    const back = before && before !== document.body && document.contains(before) ? before : outer;
    back?.focus({ preventScroll: true });
  });
}
