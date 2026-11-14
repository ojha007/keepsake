<script setup>
// Photo grid with optional month or day headings and infinite scroll (emits "more" near the bottom).
// Each month (or day) is its own section; sections far from the screen are swapped for an empty block of the
// same height, so a long scroll through thousands of photos stays quick.
// Selecting several photos: tap "Select" (or long-press a photo on a phone, or the tick on a computer), then use
// the bar at the bottom. Swipe sideways across photos to select a run of them; Shift-click selects a range; Esc cancels.
// Pinch (or Ctrl + scroll) to make photos bigger or smaller.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useDragSelect } from "@/composables/useDragSelect.js";
import { useNearScreen } from "@/composables/useNearScreen.js";
import { usePinchSteps } from "@/composables/usePinchSteps.js";
import SelectionBar from "@/components/photos/SelectionBar.vue";
import Icon from "@/components/ui/Icon.vue";
import { formatDate, formatDuration, formatLongDate, formatTime, groupItems, plural } from "@/lib/format.js";
import { accountName } from "@/lib/session.js";
import { GRID_ZOOM, cropPosition, gridLayout, gridZoom, ratio, zoomGrid } from "@/lib/layout.js";

const props = defineProps({
  items: { type: Array, required: true },
  groupBy: { type: String, default: "none" }, // "month" or "day": headings that stay at the top while scrolling
  loading: { type: Boolean, default: false },
  hasMore: { type: Boolean, default: false },
  toolsTo: { type: String, default: null }, // show Layout and Select in the page's toolbar (a CSS selector) instead
  selectable: { type: Boolean, default: true },
  albumId: { type: String, default: null }, // enables "Remove from album"
  place: { type: String, default: "library" }, // library | hidden | deleted: which actions the selection bar offers
  manage: { type: Boolean, default: true },    // offer Hide / Delete (off for lists that aren't the library itself)
});
const emit = defineEmits(["open", "more", "removed", "unfavourited"]);

const groups = computed(() => groupItems(props.items, props.groupBy));

// ---- selection ----
const selecting = ref(false);
const selected = ref(new Set());
let anchor = -1;
const selectedItems = computed(() => props.items.filter((it) => selected.value.has(it.id)));

function setSelected(next) {
  selected.value = next;
}
function toggle(index, e) {
  const id = props.items[index].id;
  const next = new Set(selected.value);
  if (e?.shiftKey && anchor >= 0) {
    const [a, b] = anchor < index ? [anchor, index] : [index, anchor];
    for (let i = a; i <= b; i++) next.add(props.items[i].id);
  } else if (next.has(id)) {
    next.delete(id);
  } else {
    next.add(id);
  }
  anchor = index;
  selecting.value = true;
  setSelected(next);
}
function clear() {
  selecting.value = false;
  setSelected(new Set());
  anchor = -1;
}
function selectAll() {
  selecting.value = true;
  setSelected(new Set(props.items.map((it) => it.id)));
}
// keep the selection to photos that are still listed (after a reload or removal)
watch(() => props.items, (items) => {
  if (!selected.value.size) return;
  const ids = new Set(items.map((it) => it.id));
  setSelected(new Set([...selected.value].filter((id) => ids.has(id))));
});

// long-press on touch screens starts selecting
let pressTimer = null;
let pressed = false;
function pointerDown(index, e) {
  if (!props.selectable || e.pointerType === "mouse") return;
  pressed = false;
  clearTimeout(pressTimer);
  pressTimer = setTimeout(() => {
    pressed = true;
    toggle(index);
    navigator.vibrate?.(10);
  }, 450);
}
const cancelPress = () => clearTimeout(pressTimer);

function click(index, e) {
  if (pressed || drag.justDragged()) { // a long-press or a drag already handled it
    pressed = false;
    return;
  }
  if (selecting.value) toggle(index, e);
  else emit("open", index);
}

// ---- drag across photos to select a run of them
let dragBase = null;
const drag = useDragSelect({
  enabled: () => selecting.value,
  indexAt: (e) => {
    const cell = e.target.closest?.("[data-index]");
    if (!cell) return null;
    cancelPress();
    dragBase = new Set(selected.value);
    return Number(cell.dataset.index);
  },
  apply: (from, to) => {
    const adding = !dragBase.has(props.items[from].id);
    const next = new Set(dragBase);
    const [a, b] = from < to ? [from, to] : [to, from];
    for (let i = a; i <= b; i++) (adding ? next.add(props.items[i].id) : next.delete(props.items[i].id));
    anchor = to;
    setSelected(next);
  },
});

// ---- far-away sections leave the page
const near = useNearScreen();

// ---- pinch to change the photo size, keeping the section at the top of the screen in place
const pinch = usePinchSteps(async (step) => {
  const top = [...document.querySelectorAll(".grid .group")].find((g) => g.getBoundingClientRect().bottom > 80);
  const before = top?.getBoundingClientRect().top;
  if (!zoomGrid(step)) return;
  near.remeasure();
  await nextTick();
  if (top?.isConnected) window.scrollBy(0, top.getBoundingClientRect().top - before);
});
watch(gridLayout, () => near.remeasure());
const zoomStyle = computed(() => ({ "--zoom": GRID_ZOOM[gridZoom.value] }));

const onKey = (e) => { if (e.key === "Escape" && selecting.value) clear(); };

// infinite scroll: ask for the next page while the end of the grid is within MORE_PX of the screen. Checked when it
// comes near and again whenever a page arrives: the observer only reports changes, so if the end was already near
// when a page finished loading (a fast scroll, a big screen), nothing else would ask.
const MORE_PX = 800;
const sentinel = ref(null);
let observer;
function maybeMore() {
  if (!props.hasMore || props.loading || !sentinel.value) return;
  if (sentinel.value.getBoundingClientRect().top < window.innerHeight + MORE_PX) emit("more");
}
watch(() => [props.loading, props.hasMore, props.items.length], () => nextTick(maybeMore));
onMounted(() => {
  // a fast scroll can report "left" and "came back" together: what counts is the latest
  observer = new IntersectionObserver((e) => { if (e.at(-1).isIntersecting) maybeMore(); }, { rootMargin: `${MORE_PX}px` });
  if (sentinel.value) observer.observe(sentinel.value);
  document.addEventListener("keydown", onKey);
});
onBeforeUnmount(() => {
  observer?.disconnect();
  document.removeEventListener("keydown", onKey);
  clearTimeout(pressTimer);
});

const label = (it) => [formatDate(it.taken_at), ...(it.people || [])].join(", ");
const kind = (it) => (it.type === "video" ? `Video ${formatDuration(it.duration)}` : it.type === "live" ? "Live Photo" : "Photo");
const details = (it) => [kind(it), (it.people || []).join(", "), it.account ? accountName(it.account) : ""].filter(Boolean).join(" · ");

function onRemoved(ids) {
  emit("removed", ids);
  clear();
}
</script>

<template>
  <Teleport :to="toolsTo || 'body'" :disabled="!toolsTo" defer>
  <div v-if="items.length" class="tools" :class="{ inline: toolsTo }">
    <div class="seg" role="group" aria-label="Layout">
      <button type="button" :aria-pressed="gridLayout === 'whole'" title="Whole photos" @click="gridLayout = 'whole'">
        <Icon name="layout-whole" :size="16" />
        <span>Whole</span></button>
      <button type="button" :aria-pressed="gridLayout === 'squares'" title="Squares" @click="gridLayout = 'squares'">
        <Icon name="layout-squares" :size="16" />
        <span>Squares</span></button>
      <button type="button" :aria-pressed="gridLayout === 'list'" title="List" @click="gridLayout = 'list'">
        <Icon name="layout-list" :size="16" />
        <span>List</span></button>
    </div>
    <template v-if="selectable">
      <button v-if="!selecting" class="btn small ghost" type="button" @click="selecting = true">Select</button>
      <span v-else class="hint">Tap or swipe across photos</span>
    </template>
  </div>
  </Teleport>
  <div class="grid" :class="[gridLayout, { selecting }]" :style="zoomStyle" v-on="{ ...pinch.handlers, ...drag.handlers }">
    <section v-for="g in groups" :key="g.key" class="group">
      <h3 v-if="g.label" class="month" :class="groupBy" :data-month="g.month">{{ g.label }}
        <span v-if="groupBy === 'day'" class="count">{{ plural(g.entries.length, "photo") }}</span></h3>
      <div v-if="!near.shows(g.key)" :ref="(el) => near.track(el, g.key)" class="cells placeholder"
        :style="{ height: `${near.height(g.key)}px` }" aria-hidden="true"></div>
      <div v-else :ref="(el) => near.track(el, g.key)" class="cells">
        <div v-for="{ item, index } in g.entries" :key="item.id" class="cell" :class="{ on: selected.has(item.id) }" :data-index="index"
          :style="gridLayout === 'whole' ? { '--r': ratio(item) } : null">
          <button class="tile" type="button" :aria-label="label(item)" :aria-pressed="selecting ? selected.has(item.id) : undefined"
            @click="click(index, $event)" @pointerdown="pointerDown(index, $event)" @pointerup="cancelPress" @pointerleave="cancelPress"
            @pointercancel="cancelPress" @contextmenu="selectable && $event.pointerType !== 'mouse' && $event.preventDefault()">
            <img :src="item.thumb_url" alt="" loading="lazy" decoding="async" draggable="false"
              :style="gridLayout !== 'whole' ? { objectPosition: cropPosition(item) } : null" @load="$event.target.classList.add('loaded')" />
            <template v-if="gridLayout !== 'list'">
              <span v-if="item.type === 'video'" class="badge">▶ {{ formatDuration(item.duration) }}</span>
              <span v-else-if="item.type === 'live'" class="badge">LIVE</span>
              <span v-if="item.fav" class="fav" aria-label="Favourite">♥</span>
            </template>
            <template v-else>
              <span class="info">
                <b>{{ formatLongDate(item.taken_at) }}</b>
                <span>{{ formatTime(item.taken_at) }} · {{ details(item) }}</span>
              </span>
              <span class="tags">
                <span v-if="item.archived === false" class="pill" title="Not archived yet: still only in iCloud">In iCloud</span>
                <span v-if="item.fav" class="lfav" aria-label="Favourite">♥</span>
              </span>
            </template>
          </button>
          <button v-if="selectable" class="check" type="button" tabindex="-1" aria-hidden="true" @click.stop="toggle(index, $event)">
            <Icon name="check" :size="14" />
          </button>
        </div>
        <span v-if="gridLayout === 'whole'" class="filler" aria-hidden="true"></span>
      </div>
    </section>
  </div>
  <div ref="sentinel" class="more" aria-hidden="true">{{ loading ? "Loading…" : "" }}</div>
  <div v-if="selecting" class="bar-space" aria-hidden="true"></div>
  <SelectionBar v-if="selecting" :items="selectedItems" :total="items.length" :album-id="albumId"
    :list="manage ? items : null" :place="place"
    @clear="clear" @select-all="selectAll" @removed="onRemoved" @unfavourited="emit('unfavourited', $event)" />
</template>

<style scoped>
.tools { display: flex; justify-content: space-between; align-items: center; gap: 8px; min-height: 34px; margin: -6px 0 6px; }
.tools.inline { margin: 0; min-height: 0; gap: 6px; }
.seg { display: inline-flex; background: var(--surface-2); border-radius: 999px; padding: 2px; }
.seg button { display: inline-flex; align-items: center; gap: 5px; border: 0; background: none; color: var(--muted); font: inherit;
  font-size: 12px; font-weight: 600; padding: 5px 10px; border-radius: 999px; cursor: pointer; }
.seg button svg { fill: currentColor; }
.seg button[aria-pressed="true"] { background: var(--surface); color: var(--text); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.12); }
@media (max-width: 640px) { .seg button span { display: none; } .seg button { padding: 6px 9px; } }
.hint { font-size: 13px; color: var(--muted); }
/* pinch changes --zoom; browsers still scroll, but leave two-finger pinching to us */
.grid { --zoom: 1; touch-action: pan-y; }
.group + .group { margin-top: 3px; }
.squares .cells { display: grid; grid-template-columns: repeat(auto-fill, minmax(calc(112px * var(--zoom)), 1fr)); gap: 3px; }
@media (min-width: 720px) { .squares .cells { grid-template-columns: repeat(auto-fill, minmax(calc(176px * var(--zoom)), 1fr)); gap: 4px; } }
.squares .cell { aspect-ratio: 1; }
/* whole photos: rows of equal height, each photo at its own shape (flex-grow by aspect ratio keeps rows even) */
.whole .cells { --row: calc(116px * var(--zoom)); display: flex; flex-wrap: wrap; gap: 3px; }
@media (min-width: 720px) { .whole .cells { --row: calc(190px * var(--zoom)); gap: 4px; } }
.whole .cell { flex: var(--r) 1 calc(var(--r) * var(--row)); aspect-ratio: var(--r); max-height: calc(var(--row) * 1.6); }
.whole .filler { flex: 999 1 0; height: 0; } /* the last row of a month keeps its size instead of stretching */
/* list: one row per photo with its details */
.list .cells { display: flex; flex-direction: column; gap: 2px; }
.list .tile { position: relative; inset: auto; width: 100%; display: flex; align-items: center; gap: 12px; padding: 6px 10px 6px 6px;
  background: none; border-radius: 10px; text-align: left; color: var(--text); font: inherit; cursor: pointer; }
.list .tile:hover { background: var(--surface-2); }
.list .tile img { width: 64px; height: 64px; flex: none; border-radius: 8px; background: var(--surface-2); }
@media (min-width: 720px) { .list .tile img { width: 76px; height: 76px; } }
.list .cell.on .tile { background: color-mix(in srgb, var(--accent) 14%, transparent); }
.list .cell.on .tile img { transform: none; }
.info { flex: 1; min-width: 0; display: grid; gap: 2px; }
.info b { font-size: 14px; font-weight: 600; }
.info span { font-size: 13px; color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tags { display: flex; align-items: center; gap: 8px; flex: none; }
.pill { font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 999px; background: var(--surface-2); color: var(--muted); }
.lfav { color: var(--accent); font-size: 16px; }
.list .check { top: 50%; left: 4px; transform: translateY(-50%); }
.month { margin: 12px 0 4px; padding: 8px 2px 6px; font-family: var(--font-display); font-size: 18px; font-weight: 600;
  /* stays at the top while you scroll through that month */
  position: sticky; top: calc(55px + max(10px, env(safe-area-inset-top))); z-index: 4; /* just under the header */
  background: color-mix(in srgb, var(--bg) 88%, transparent); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); }
.group:first-child .month { margin-top: 2px; }
.month.day { font-size: 15px; display: flex; align-items: baseline; gap: 8px; }
.month .count { font-family: var(--font-body, inherit); font-size: 12px; font-weight: 600; color: var(--muted); }
.cell { position: relative; }
.tile { position: absolute; inset: 0; padding: 0; border: 0; overflow: hidden; border-radius: 6px;
  /* a soft shimmer until the photo arrives */
  background: linear-gradient(100deg, var(--surface-2) 30%, color-mix(in srgb, var(--surface-2) 55%, var(--surface)) 50%, var(--surface-2) 70%) 0 0 / 300% 100%;
  animation: shimmer 1.4s ease-in-out infinite;
  -webkit-touch-callout: none; user-select: none; touch-action: manipulation; }
.tile img { width: 100%; height: 100%; object-fit: cover; opacity: 0; transition: opacity 0.25s, transform 0.2s; }
.tile img.loaded { opacity: 1; }
@media (hover: hover) { .grid:not(.selecting) .tile:hover img { transform: scale(1.03); } }
.cell.on .tile img { transform: scale(0.88); border-radius: 6px; }
.cell.on .tile { background: color-mix(in srgb, var(--accent) 25%, var(--surface-2)); }
.badge { position: absolute; right: 6px; bottom: 6px; color: #fff; font-size: 11px; font-weight: 700;
  background: rgba(0, 0, 0, 0.55); padding: 2px 6px; border-radius: 6px; }
.fav { position: absolute; left: 6px; bottom: 4px; color: #fff; font-size: 16px; text-shadow: 0 1px 3px rgba(0, 0, 0, 0.6); }
/* the tick: shown on hover (computers), always while selecting */
.check { position: absolute; top: 6px; left: 6px; width: 24px; height: 24px; padding: 0; border-radius: 50%;
  border: 2px solid #fff; background: rgba(0, 0, 0, 0.25); color: transparent; display: grid; place-items: center;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.35); opacity: 0; transition: opacity 0.15s; cursor: pointer; }
@media (hover: hover) { .cell:hover .check { opacity: 1; } }
.selecting .check { opacity: 1; pointer-events: none; }
.cell.on .check { background: var(--accent); border-color: #fff; color: #fff; }
.more { height: 64px; display: grid; place-items: center; color: var(--muted); font-size: 13px; }
.bar-space { height: 84px; }
.tile:has(img.loaded) { animation: none; }
@keyframes shimmer { from { background-position: 100% 0; } to { background-position: 0 0; } }
@media (prefers-reduced-motion: reduce) { .tile { animation: none; } }
</style>
