// A bottom sheet you can drag down by its top to close. Bind `handlers` on the drag area and `style` on the sheet.
import { computed, reactive } from "vue";

export function useDragToClose(close, { threshold = 70 } = {}) {
  const drag = reactive({ y: 0, start: null });
  const handlers = {
    pointerdown(e) {
      drag.start = e.clientY;
      e.currentTarget.setPointerCapture?.(e.pointerId);
    },
    pointermove(e) {
      if (drag.start !== null) drag.y = Math.max(0, e.clientY - drag.start);
    },
    pointerup: end,
    pointercancel: end,
  };
  function end() {
    if (drag.start === null) return;
    if (drag.y > threshold) close();
    drag.start = null;
    drag.y = 0;
  }
  const style = computed(() => (drag.y ? { transform: `translateY(${drag.y}px)`, transition: "none" } : null));
  return { handlers, style };
}
