<script setup>
// The year rail on the right edge of the timeline: shows where you are in the whole library and lets you
// drag (or tap a year) to jump anywhere. Spacing follows how many photos each month has, like a scrollbar.
import { computed, onBeforeUnmount, onMounted, ref } from "vue";

const props = defineProps({
  months: { type: Array, required: true }, // [["2024-04", 312], ...] newest first
  current: { type: String, default: "" },  // the month at the top of the screen
});
const emit = defineEmits(["jump"]);

const rail = ref(null);
const height = ref(400);
const hover = ref(null); // { y, month }
const dragging = ref(false);
const awake = ref(false);
let sleepTimer = null;
let ro = null;

const total = computed(() => props.months.reduce((n, [, c]) => n + c, 0) || 1);
// each month's start, as a fraction of the rail
const stops = computed(() => {
  let acc = 0;
  return props.months.map(([month, count]) => {
    const top = acc / total.value;
    acc += count;
    return { month, top, end: acc / total.value };
  });
});
// one label per year, skipping years that would overlap the one above
const years = computed(() => {
  const out = [];
  let lastPx = -100;
  for (const s of stops.value) {
    const year = s.month.slice(0, 4);
    if (out.length && out.at(-1).year === year) continue;
    const px = s.top * height.value;
    if (px - lastPx >= 20) {
      out.push({ year, top: s.top, month: s.month });
      lastPx = px;
    } else {
      out.push({ year, top: s.top, month: s.month, hidden: true });
    }
  }
  return out;
});
const marker = computed(() => {
  const s = stops.value.find((x) => x.month <= props.current) || stops.value[0];
  return s ? s.top : 0;
});

const label = (month) => new Date(`${month}-15T00:00:00Z`).toLocaleDateString(undefined, { month: "long", year: "numeric", timeZone: "UTC" });

function monthAt(clientY) {
  const r = rail.value.getBoundingClientRect();
  const f = Math.min(Math.max((clientY - r.top) / r.height, 0), 0.9999);
  const s = stops.value.find((x) => f < x.end) || stops.value.at(-1);
  return { y: f * r.height, month: s.month };
}

function down(e) {
  dragging.value = true;
  rail.value.setPointerCapture?.(e.pointerId);
  hover.value = monthAt(e.clientY);
  wake();
}
function move(e) {
  if (dragging.value || e.pointerType === "mouse") hover.value = monthAt(e.clientY);
  wake();
}
function up(e) {
  if (!dragging.value) return;
  dragging.value = false;
  const { month } = monthAt(e.clientY);
  hover.value = null;
  emit("jump", month);
}
function leave() {
  if (!dragging.value) hover.value = null;
}

function wake() {
  awake.value = true;
  clearTimeout(sleepTimer);
  sleepTimer = setTimeout(() => { if (!dragging.value) awake.value = false; }, 1600);
}

onMounted(() => {
  ro = new ResizeObserver(([e]) => { height.value = e.contentRect.height || 400; });
  ro.observe(rail.value);
  window.addEventListener("scroll", wake, { passive: true });
});
onBeforeUnmount(() => {
  ro?.disconnect();
  window.removeEventListener("scroll", wake);
  clearTimeout(sleepTimer);
});
</script>

<template>
  <nav ref="rail" class="rail" :class="{ awake: awake || dragging, dragging }" aria-label="Jump to a year"
    @pointerdown="down" @pointermove="move" @pointerup="up" @pointercancel="dragging = false; hover = null" @pointerleave="leave">
    <span class="track" aria-hidden="true"></span>
    <span class="marker" :style="{ top: `${marker * 100}%` }" aria-hidden="true"></span>
    <button v-for="y in years" :key="y.year" class="year" :class="{ hidden: y.hidden }" type="button"
      :style="{ top: `${y.top * 100}%` }" :aria-label="`Jump to ${y.year}`" :tabindex="y.hidden ? -1 : 0"
      @click.stop="emit('jump', y.month)" @pointerdown.stop>{{ y.year }}</button>
    <span v-if="hover" class="bubble" :style="{ top: `${hover.y}px` }" aria-hidden="true">{{ label(hover.month) }}</span>
  </nav>
</template>

<style scoped>
.rail { position: fixed; z-index: 20; right: 0; top: 76px; bottom: calc(24px + var(--tabbar)); width: 52px; touch-action: none; user-select: none;
  opacity: 0.35; transition: opacity 0.25s; cursor: ns-resize; }
@media (hover: hover) { .rail:hover { opacity: 1; } }
.rail.awake { opacity: 1; }
.track { position: absolute; right: 10px; top: 0; bottom: 0; width: 2px; border-radius: 2px; background: var(--line); }
.marker { position: absolute; right: 5px; width: 12px; height: 4px; margin-top: -2px; border-radius: 4px; background: var(--accent);
  transition: top 0.2s; }
.year { position: absolute; right: 16px; transform: translateY(-50%); border: 0; padding: 1px 6px; border-radius: 999px;
  background: color-mix(in srgb, var(--surface) 85%, transparent); color: var(--muted); font: inherit; font-size: 11px;
  font-weight: 700; cursor: pointer; }
.year:hover, .year:focus-visible { color: var(--text); }
.year.hidden { visibility: hidden; }
.bubble { position: absolute; right: 56px; transform: translateY(-50%); white-space: nowrap; pointer-events: none;
  background: var(--text); color: var(--bg); font-size: 13px; font-weight: 700; padding: 6px 12px; border-radius: 999px;
  box-shadow: var(--shadow); }
@media (max-width: 719px) { .rail { top: 76px; width: 44px; } .year { font-size: 10px; } }
/* on touch screens the rail only takes touches right after scrolling, so taps on photos underneath still work,
   and shows a handle to drag instead of every year (the month bubble says where you are) */
@media (hover: none) {
  .rail:not(.awake) { pointer-events: none; opacity: 0; }
  .year { visibility: hidden; }
  .track { display: none; }
  .marker { right: 3px; width: 30px; height: 44px; margin-top: -22px; border-radius: 22px 0 0 22px; transition: none;
    background: var(--surface); box-shadow: var(--shadow); border: 1px solid var(--line); }
  .marker::before, .marker::after { content: ""; position: absolute; left: 50%; width: 10px; margin-left: -4px; border: 5px solid transparent; }
  .marker::before { top: 7px; border-bottom-color: var(--muted); border-top-width: 0; }
  .marker::after { bottom: 7px; border-top-color: var(--muted); border-bottom-width: 0; }
  .dragging .marker { display: none; }
}
</style>
