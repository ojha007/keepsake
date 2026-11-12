// How photo grids look: "whole" (rows of photos at their real shape, nothing cut off), "squares"
// (a tidy square grid, cropped around the people in each photo) or "list" (one row per photo with its
// date, people and account). Remembered on this device.
import { ref, watch } from "vue";

const KEY = "keepsake.grid";
function read() {
  try {
    const v = localStorage.getItem(KEY);
    return v === "squares" || v === "list" ? v : "whole";
  } catch {
    return "whole";
  }
}
export const gridLayout = ref(read());
watch(gridLayout, (v) => {
  try {
    localStorage.setItem(KEY, v);
  } catch { /* private mode etc. */ }
});

// How big photos are in grids: pinch on a phone (or pinch on a trackpad, or Ctrl + scroll) to change it.
// Remembered on this device.
export const GRID_ZOOM = [0.55, 0.75, 1, 1.35, 1.8];
const ZOOM_KEY = "keepsake.grid.zoom";
function readZoom() {
  try {
    const v = Number(localStorage.getItem(ZOOM_KEY));
    return Number.isInteger(v) && v >= 0 && v < GRID_ZOOM.length ? v : 2;
  } catch {
    return 2;
  }
}
export const gridZoom = ref(readZoom()); // index into GRID_ZOOM
watch(gridZoom, (v) => {
  try {
    localStorage.setItem(ZOOM_KEY, String(v));
  } catch { /* private mode etc. */ }
});
/** Bigger (+1) or smaller (-1) photos; returns whether it changed. */
export function zoomGrid(step) {
  const next = Math.min(GRID_ZOOM.length - 1, Math.max(0, gridZoom.value + step));
  if (next === gridZoom.value) return false;
  gridZoom.value = next;
  return true;
}

/** Shape used for the "whole" layout; very wide panoramas and tall screenshots are capped. */
export function ratio(item) {
  const r = item.w && item.h ? item.w / item.h : 1;
  return Math.min(2.4, Math.max(0.5, r));
}

/**
 * CSS object-position (or background-position) for cropping a photo into a box of shape `box` (width/height,
 * 1 = square): keeps the people (item.focus = [x, y] fractions) in view. Without faces, photos that lose
 * their top and bottom lean towards the top, where heads usually are.
 */
export function cropPosition(item, box = 1) {
  const r = item.w && item.h ? item.w / item.h : 1;
  const [fx, fy] = item.focus || [0.5, r < box ? 0.4 : 0.5];
  const pos = (f, visible) => {
    if (visible >= 0.999) return 50;
    const start = Math.min(Math.max(f - visible / 2, 0), 1 - visible);
    return Math.round((start / (1 - visible)) * 100);
  };
  return r >= box ? `${pos(fx, box / r)}% 50%` : `50% ${pos(fy, r / box)}%`;
}
