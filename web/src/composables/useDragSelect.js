// Select many photos by dragging across them (like Apple Photos): while selecting, start a sideways swipe (or a
// mouse drag) on a photo and every photo between it and your finger is selected, or unselected if the first one
// already was. Scrolling up and down still works; near the top or bottom of the screen the page scrolls along.
//
//   const drag = useDragSelect({ enabled, indexAt, apply })   bind drag.handlers on the grid; check drag.justDragged()
import { onBeforeUnmount } from "vue";

const START_PX = 12;
const EDGE_PX = 90;

export function useDragSelect({ enabled, indexAt, apply }) {
  let start = null;      // { x, y, index, pointerId }
  let active = false;
  let last = { x: 0, y: 0 };
  let dragged = false;
  let raf = 0;

  function cellIndex(x, y) {
    const cell = document.elementFromPoint(x, y)?.closest?.("[data-index]");
    return cell ? Number(cell.dataset.index) : null;
  }
  function update() {
    const i = cellIndex(last.x, last.y);
    if (i !== null) apply(start.index, i);
  }
  function autoScroll() {
    if (!active) return;
    const h = window.innerHeight;
    const step = last.y > h - EDGE_PX ? 14 : last.y < EDGE_PX + 60 ? -14 : 0;
    if (step) {
      window.scrollBy(0, step);
      update();
    }
    raf = requestAnimationFrame(autoScroll);
  }
  function stop() {
    if (active) dragged = true;
    active = false;
    start = null;
    cancelAnimationFrame(raf);
  }

  const handlers = {
    pointerdown(e) {
      if (!enabled() || e.button > 0) return;
      const index = indexAt(e);
      if (index === null) return;
      start = { x: e.clientX, y: e.clientY, index, pointerId: e.pointerId };
      dragged = false;
    },
    pointermove(e) {
      if (!start || e.pointerId !== start.pointerId) return;
      last = { x: e.clientX, y: e.clientY };
      if (!active) {
        const dx = Math.abs(e.clientX - start.x);
        const dy = Math.abs(e.clientY - start.y);
        if (dx < START_PX || dx < dy) return; // up and down is scrolling
        active = true;
        e.currentTarget.setPointerCapture?.(e.pointerId);
        raf = requestAnimationFrame(autoScroll);
      }
      e.preventDefault();
      update();
    },
    pointerup: stop,
    pointercancel: stop,
  };
  /** True right after a drag ended, so the click that follows it is ignored (once). */
  function justDragged() {
    const was = dragged;
    dragged = false;
    return was;
  }
  onBeforeUnmount(() => cancelAnimationFrame(raf));
  return { handlers, justDragged, isDragging: () => active };
}
