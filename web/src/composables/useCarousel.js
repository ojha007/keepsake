// The viewer's carousel: swipe between photos, pinch or double-tap to zoom, drag to pan, swipe down to close,
// and press and hold (a Live Photo plays while you hold it, like on the iPhone).
//
// The previous and next photos sit beside the current one. A swipe drags them in; letting go glides to the next
// photo (a quick flick is enough). While a slide is moving nothing else can start one, so photos can't be skipped.
//
//   const c = useCarousel({ stage, index, count, onGo, onClose, onTap, onSwipe, onHold, onHoldEnd, canDismiss, onActivity, canZoom })
//   <div ref="stage" v-on="c.handlers"> <div class="track" :style="c.trackStyle"> panes at c.paneStyle(d) ...
//
// onSwipe("up" | "down") may handle a vertical swipe on phones (the details sheet) and return true.
// onHold() runs after a press of HOLD_MS without moving; return true if it did something (then onHoldEnd() runs on
// release and the press isn't a tap).
import { computed, reactive } from "vue";

export const GAP = 16;        // px between photos while sliding
export const SLIDE_MS = 300;
const ZOOM = 2.5;
const CLOSE_PX = 110;         // swipe down this far to close
const SWIPE_PX = 60;          // vertical swipe for onSwipe
const TAP_MS = 300;           // two taps within this = double tap
const MOVE_PX = 10;           // less than this is a tap, not a drag
const HOLD_MS = 350;          // press this long without moving: a hold
const MAX_ZOOM = 5;

export function useCarousel({ stage, index, count, onGo, onClose, onTap = () => {}, onSwipe = () => false,
  onHold = () => false, onHoldEnd = () => {}, canDismiss = () => true, onActivity = () => {}, canZoom = () => true }) {
  const zoom = reactive({ scale: 1, x: 0, y: 0 });
  const track = reactive({ x: 0, y: 0, anim: false, sliding: false, dragging: false });
  const width = () => stage.value?.clientWidth || window.innerWidth;

  // ---- zoom
  function resetZoom() {
    Object.assign(zoom, { scale: 1, x: 0, y: 0 });
  }
  function toggleZoom(clientX, clientY) {
    if (zoom.scale > 1 || !canZoom()) {
      resetZoom();
      return;
    }
    const r = stage.value.getBoundingClientRect();
    zoom.scale = ZOOM; // keep the tapped point under the finger
    zoom.x = (r.left + r.width / 2 - clientX) * (ZOOM - 1);
    zoom.y = (r.top + r.height / 2 - clientY) * (ZOOM - 1);
  }

  // ---- sliding
  let slideTimer = null;
  function slide(dir) {
    if (track.sliding || zoom.scale > 1) return;
    const target = index.value + dir;
    if (target < 0 || target >= count.value) {
      snapBack();
      return;
    }
    Object.assign(track, { sliding: true, anim: true, x: -dir * (width() + GAP), y: 0 });
    clearTimeout(slideTimer);
    slideTimer = setTimeout(() => {
      onGo(target);
      slideTimer = setTimeout(finishSlide, 400); // safety net if the photo didn't change
    }, SLIDE_MS);
  }
  function finishSlide() {
    // the photo changed: the pane that slid in is now the middle one, so put the track back without animating
    clearTimeout(slideTimer);
    Object.assign(track, { anim: false, x: 0, y: 0 });
    requestAnimationFrame(() => requestAnimationFrame(() => { track.sliding = false; }));
  }
  function snapBack() {
    Object.assign(track, { anim: true, x: 0, y: 0 });
    setTimeout(() => { track.anim = false; }, SLIDE_MS);
  }
  /** Call when the current photo changes. */
  function photoChanged() {
    if (track.sliding) finishSlide();
    resetZoom();
  }

  // ---- pinch: the point between your fingers stays under them while the photo grows or shrinks
  const pointers = new Map(); // pointerId -> { x, y }
  let pinch = null;
  const spread = () => {
    const [a, b] = [...pointers.values()];
    return { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, m: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 } };
  };
  function centre() {
    const r = stage.value.getBoundingClientRect();
    return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
  }
  function startPinch() {
    const { d, m } = spread();
    const c = centre();
    // the photo point under the fingers, in unzoomed coordinates from the centre
    pinch = { d, s: zoom.scale, qx: (m.x - c.x - zoom.x) / zoom.scale, qy: (m.y - c.y - zoom.y) / zoom.scale };
    start = null;
    cancelHold();
    Object.assign(track, { x: 0, y: 0, dragging: true }); // no easing while the fingers move
  }
  function movePinch() {
    if (!canZoom()) return;
    const { d, m } = spread();
    const c = centre();
    const s = Math.min(MAX_ZOOM, Math.max(1, pinch.s * (d / pinch.d)));
    Object.assign(zoom, { scale: s, x: m.x - c.x - s * pinch.qx, y: m.y - c.y - s * pinch.qy });
  }
  function endPinch() {
    pinch = null;
    track.dragging = false;
    if (zoom.scale < 1.05) resetZoom();
  }

  // ---- press and hold
  let holdTimer = null;
  let holding = false;
  function cancelHold() {
    clearTimeout(holdTimer);
  }

  // ---- pointer gestures
  let start = null;
  let lastTap = 0;
  let samples = [];
  function pointerdown(e) {
    if (e.button > 0 || e.target.closest("button, a, video")) return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    stage.value.setPointerCapture?.(e.pointerId);
    if (pointers.size === 2 && !track.sliding) {
      startPinch();
      return;
    }
    if (pointers.size > 1 || track.sliding) return;
    start = { x: e.clientX, y: e.clientY, zx: zoom.x, zy: zoom.y };
    samples = [{ x: e.clientX, t: e.timeStamp }];
    Object.assign(track, { anim: false, dragging: true });
    cancelHold();
    if (zoom.scale === 1) holdTimer = setTimeout(() => { if (start && onHold()) holding = true; }, HOLD_MS);
  }
  function pointermove(e) {
    onActivity();
    if (pointers.has(e.pointerId)) pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinch) {
      if (pointers.size >= 2) movePinch();
      return;
    }
    if (!start) return;
    const dx = e.clientX - start.x;
    const dy = e.clientY - start.y;
    if (Math.hypot(dx, dy) > MOVE_PX) cancelHold();
    if (holding) return;
    samples.push({ x: e.clientX, t: e.timeStamp });
    if (samples.length > 5) samples.shift();
    if (zoom.scale > 1) { // pan
      zoom.x = start.zx + dx;
      zoom.y = start.zy + dy;
      return;
    }
    if (Math.abs(dy) > Math.abs(dx) && e.pointerType !== "mouse") {
      track.x = 0;
      track.y = dy > 0 && canDismiss() ? dy : 0; // follows the finger down, to close
    } else {
      const edge = (dx > 0 && index.value === 0) || (dx < 0 && index.value === count.value - 1);
      track.x = edge ? dx * 0.3 : dx; // stretch at the first and last photo
      track.y = 0;
    }
  }
  function pointerup(e) {
    pointers.delete(e.pointerId);
    if (pinch) {
      if (pointers.size < 2) endPinch();
      return;
    }
    cancelHold();
    if (holding) {
      holding = false;
      start = null;
      track.dragging = false;
      onHoldEnd();
      return;
    }
    if (!start) return;
    const dx = e.clientX - start.x;
    const dy = e.clientY - start.y;
    const first = samples[0];
    const velocity = first ? (e.clientX - first.x) / Math.max(1, e.timeStamp - first.t) : 0; // px per ms
    track.dragging = false;
    start = null;
    if (zoom.scale > 1) return;
    if (Math.hypot(dx, dy) > MOVE_PX) {
      released(e, dx, dy, velocity);
      return;
    }
    tapped(e);
  }
  function released(e, dx, dy, velocity) {
    const vertical = Math.abs(dy) > Math.abs(dx) && e.pointerType !== "mouse";
    if (vertical && Math.abs(dy) > SWIPE_PX && onSwipe(dy < 0 ? "up" : "down")) {
      snapBack();
      return;
    }
    if (track.y > CLOSE_PX) onClose();
    else if (Math.abs(dx) > Math.abs(dy) && (Math.abs(dx) > width() * 0.2 || (Math.abs(velocity) > 0.35 && Math.abs(dx) > 25))) slide(dx < 0 ? 1 : -1);
    else snapBack();
  }
  function tapped(e) {
    const now = Date.now();
    if (now - lastTap < TAP_MS) {
      toggleZoom(e.clientX, e.clientY);
      lastTap = 0;
      return;
    }
    lastTap = now;
    if (e.pointerType !== "mouse") setTimeout(() => { if (lastTap === now) onTap(); }, TAP_MS);
  }

  return {
    zoom, track, slide, snapBack, resetZoom, photoChanged,
    handlers: { pointerdown, pointermove, pointerup, pointercancel: pointerup },
    trackStyle: computed(() => ({ transform: `translate3d(${track.x}px, ${track.y}px, 0)` })),
    zoomStyle: computed(() => (zoom.scale > 1 ? { transform: `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.scale})` } : null)),
    backdropStyle: computed(() => (track.y ? { opacity: Math.max(0.2, 1 - track.y / 400) } : {})),
    paneStyle: (d) => ({ transform: `translateX(calc(${d * 100}% + ${d * GAP}px))` }),
  };
}
