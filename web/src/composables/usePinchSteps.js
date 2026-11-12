// Pinch (two fingers, or a trackpad pinch / Ctrl + scroll on a computer) in discrete steps: onStep(+1) when
// spreading apart (bigger), onStep(-1) when pinching together (smaller). Bind `handlers` on the element; give it
// `touch-action: pan-y` so the browser scrolls but leaves pinching to us.
const RATIO = 1.3;  // how far the fingers move for one step
const WHEEL = 60;   // trackpad pinch / Ctrl + scroll distance for one step

export function usePinchSteps(onStep) {
  let base = 0;
  let wheel = 0;
  const spread = (t) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
  return {
    handlers: {
      touchstart(e) {
        if (e.touches.length === 2) base = spread(e.touches);
      },
      touchmove(e) {
        if (e.touches.length !== 2 || !base) return;
        e.preventDefault();
        const d = spread(e.touches);
        if (d / base > RATIO) { onStep(1); base = d; } else if (base / d > RATIO) { onStep(-1); base = d; }
      },
      touchend(e) {
        if (e.touches.length < 2) base = 0;
      },
      wheel(e) {
        if (!e.ctrlKey) return; // a trackpad pinch arrives as Ctrl + scroll
        e.preventDefault();
        wheel += e.deltaY;
        if (Math.abs(wheel) >= WHEEL) {
          onStep(wheel < 0 ? 1 : -1);
          wheel = 0;
        }
      },
    },
  };
}
