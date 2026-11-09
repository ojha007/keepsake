<script setup>
// Photo grid with optional month headings and infinite scroll (emits "more" near the bottom).
// Selecting several photos: tap "Select" (or long-press a photo on a phone, or the tick on a computer),
// then use the bar at the bottom. Shift-click selects a range. Esc cancels.
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import SelectionBar from "./SelectionBar.vue";
import { formatDate, formatDuration, formatLongDate, formatTime, groupByMonth } from "../lib/format.js";
import { accountName } from "../lib/session.js";
import { cropPosition, gridLayout, ratio } from "../lib/layout.js";

const props = defineProps({
  items: { type: Array, required: true },
  byMonth: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  hasMore: { type: Boolean, default: false },
  selectable: { type: Boolean, default: true },
  albumId: { type: String, default: null }, // enables "Remove from album"
  place: { type: String, default: "library" }, // library | hidden | deleted: which actions the selection bar offers
  manage: { type: Boolean, default: true },    // offer Hide / Delete (off for lists that aren't the library itself)
});
const emit = defineEmits(["open", "more", "removed", "unfavourited"]);

const groups = computed(() =>
  props.byMonth ? groupByMonth(props.items) : [{ key: "all", label: "", entries: props.items.map((item, index) => ({ item, index })) }],
);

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
  if (pressed) { // the long-press already handled it
    pressed = false;
    return;
  }
  if (selecting.value) toggle(index, e);
  else emit("open", index);
}

const onKey = (e) => { if (e.key === "Escape" && selecting.value) clear(); };

const sentinel = ref(null);
let observer;
onMounted(() => {
  observer = new IntersectionObserver((e) => {
    if (e[0].isIntersecting && props.hasMore && !props.loading) emit("more");
  }, { rootMargin: "800px" });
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
  <div v-if="items.length" class="tools">
    <div class="seg" role="group" aria-label="Layout">
      <button type="button" :aria-pressed="gridLayout === 'whole'" title="Whole photos" @click="gridLayout = 'whole'">
        <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><rect x="2" y="3" width="9" height="6" rx="1" /><rect x="12" y="3" width="6" height="6" rx="1" />
          <rect x="2" y="11" width="5" height="6" rx="1" /><rect x="8" y="11" width="10" height="6" rx="1" /></svg>
        <span>Whole</span></button>
      <button type="button" :aria-pressed="gridLayout === 'squares'" title="Squares" @click="gridLayout = 'squares'">
        <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><rect x="2" y="2" width="7" height="7" rx="1" /><rect x="11" y="2" width="7" height="7" rx="1" />
          <rect x="2" y="11" width="7" height="7" rx="1" /><rect x="11" y="11" width="7" height="7" rx="1" /></svg>
        <span>Squares</span></button>
      <button type="button" :aria-pressed="gridLayout === 'list'" title="List" @click="gridLayout = 'list'">
        <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><rect x="2" y="3" width="5" height="4" rx="1" /><rect x="9" y="4" width="9" height="2" rx="1" />
          <rect x="2" y="8.5" width="5" height="4" rx="1" /><rect x="9" y="9.5" width="9" height="2" rx="1" /><rect x="2" y="14" width="5" height="4" rx="1" />
          <rect x="9" y="15" width="9" height="2" rx="1" /></svg>
        <span>List</span></button>
    </div>
    <template v-if="selectable">
      <button v-if="!selecting" class="btn small ghost" type="button" @click="selecting = true">Select</button>
      <span v-else class="hint">Tap photos to select them</span>
    </template>
  </div>
  <div class="grid" :class="[gridLayout, { selecting }]">
    <template v-for="g in groups" :key="g.key">
      <h3 v-if="g.label" class="month" :data-month="g.key">{{ g.label }}</h3>
      <div v-for="{ item, index } in g.entries" :key="item.id" class="cell" :class="{ on: selected.has(item.id) }"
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
          <svg viewBox="0 0 24 24" width="14" height="14"><path d="M5 12.5l4.2 4.2L19 7" fill="none" stroke="currentColor" stroke-width="3"
            stroke-linecap="round" stroke-linejoin="round" /></svg>
        </button>
      </div>
      <span v-if="gridLayout === 'whole'" class="filler" aria-hidden="true"></span>
    </template>
  </div>
  <div ref="sentinel" class="more" aria-hidden="true">{{ loading ? "Loading…" : "" }}</div>
  <div v-if="selecting" class="bar-space" aria-hidden="true"></div>
  <SelectionBar v-if="selecting" :items="selectedItems" :total="items.length" :album-id="albumId"
    :list="manage ? items : null" :place="place"
    @clear="clear" @select-all="selectAll" @removed="onRemoved" @unfavourited="emit('unfavourited', $event)" />
</template>

<style scoped>
.tools { display: flex; justify-content: space-between; align-items: center; gap: 8px; min-height: 34px; margin: -6px 0 6px; }
.seg { display: inline-flex; background: var(--surface-2); border-radius: 999px; padding: 2px; }
.seg button { display: inline-flex; align-items: center; gap: 5px; border: 0; background: none; color: var(--muted); font: inherit;
  font-size: 12px; font-weight: 600; padding: 5px 10px; border-radius: 999px; cursor: pointer; }
.seg button svg { fill: currentColor; }
.seg button[aria-pressed="true"] { background: var(--surface); color: var(--text); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.12); }
@media (max-width: 380px) { .seg button span { display: none; } }
.hint { font-size: 13px; color: var(--muted); }
.grid.squares { display: grid; grid-template-columns: repeat(auto-fill, minmax(112px, 1fr)); gap: 3px; }
@media (min-width: 720px) { .grid.squares { grid-template-columns: repeat(auto-fill, minmax(176px, 1fr)); gap: 4px; } }
.squares .cell { aspect-ratio: 1; }
/* whole photos: rows of equal height, each photo at its own shape (flex-grow by aspect ratio keeps rows even) */
.grid.whole { --row: 116px; display: flex; flex-wrap: wrap; gap: 3px; }
@media (min-width: 720px) { .grid.whole { --row: 190px; gap: 4px; } }
.whole .cell { flex: var(--r) 1 calc(var(--r) * var(--row)); aspect-ratio: var(--r); max-height: calc(var(--row) * 1.6); }
.whole .month { flex: 0 0 100%; }
.whole .filler { flex: 999 1 0; height: 0; } /* the last row of a month keeps its size instead of stretching */
/* list: one row per photo with its details */
.grid.list { display: flex; flex-direction: column; gap: 2px; }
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
.month { grid-column: 1 / -1; margin: 12px 0 4px; padding: 8px 2px 6px; font-family: var(--font-display); font-size: 18px; font-weight: 600;
  /* stays at the top while you scroll through that month */
  position: sticky; top: calc(55px + max(10px, env(safe-area-inset-top))); z-index: 4; /* just under the header */
  background: color-mix(in srgb, var(--bg) 88%, transparent); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); }
.month:first-child { margin-top: 2px; }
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
