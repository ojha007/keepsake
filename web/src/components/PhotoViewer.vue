<script setup>
// Full-screen viewer. The thumbnail (already loaded in the grid) shows instantly and the full preview fades in
// over it, so moving between photos never flashes; neighbours' previews are fetched ahead.
// Swipe or arrow keys to move, swipe down (phones) or Esc to close, double-tap/double-click to zoom, drag to pan.
// Controls fade out while you look and come back on a tap or mouse move. Details live in the ⓘ panel.
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { api } from "../lib/api.js";
import { formatBytes, formatDate, formatDuration, formatLongDate, formatTime } from "../lib/format.js";
import { eraseItems, moveItems } from "../lib/library.js";
import { accountName, session, toast, toastError } from "../lib/session.js";
import AlbumPicker from "./AlbumPicker.vue";

const props = defineProps({
  items: { type: Array, required: true },
  index: { type: Number, required: true },
  albumId: { type: String, default: null }, // set when viewing inside an album
  place: { type: String, default: "library" }, // library | hidden | deleted (the list it was opened from)
  manage: { type: Boolean, default: true },    // offer Hide / Delete
});
const emit = defineEmits(["close", "go", "removed"]);
const router = useRouter();
const route = useRoute();

const item = computed(() => props.items[props.index]);
const detail = ref(null);
const picking = ref(false);
const restoring = ref(false);
const playingLive = ref(false);

// ---------- details (people, files, video) ----------
const cache = new Map();
async function fetchDetail(it) {
  if (!it) return null;
  if (!cache.has(it.id)) cache.set(it.id, api.item(it.id).catch((err) => { cache.delete(it.id); throw err; }));
  return cache.get(it.id);
}
async function load() {
  const it = item.value;
  detail.value = null;
  if (!it) return;
  try {
    const d = await fetchDetail(it);
    if (item.value?.id === it.id) detail.value = d;
  } catch (err) {
    toastError(err);
  }
}

// ---------- the picture: thumbnail first, full preview fades in; neighbours ahead of time ----------
const preloaded = new Set();
function preload() {
  for (const d of [1, -1, 2, 3]) {
    const it = props.items[props.index + d];
    const url = it?.preview_url;
    if (url && !preloaded.has(url)) {
      preloaded.add(url);
      const img = new Image();
      img.decoding = "async";
      img.src = url;
    }
  }
}


// ---------- actions ----------
async function toggleFav() {
  const it = item.value;
  const on = !it.fav;
  it.fav = on; // optimistic
  try {
    await api.favorite(it.id, on);
  } catch (err) {
    it.fav = !on;
    toastError(err);
  }
}
// hide / unhide / delete / recover / erase: the photo leaves this list and the viewer moves on to the next one
const place = computed(() => detail.value?.place || props.place);
async function leaveTo() {
  const i = props.index;
  const next = props.items[i + 1] || props.items[i - 1];
  if (next) await router.replace({ query: { ...route.query, photo: next.id } });
  else emit("close");
}
async function act(kind) {
  const id = item.value.id;
  if (await moveItems(kind, props.items, [item.value], leaveTo)) cache.delete(id); // its place changed
}
const erase = () => eraseItems(props.items, [item.value], leaveTo);

async function removeFromAlbum() {
  try {
    await api.removeFromAlbum(props.albumId, item.value.id);
    toast("Removed from album");
    emit("removed", item.value.id);
  } catch (err) {
    toastError(err);
  }
}
async function restore() {
  restoring.value = true;
  try {
    toast((await api.restore(item.value.id)).message);
    cache.delete(item.value.id);
    await load();
  } catch (err) {
    toastError(err);
  } finally {
    restoring.value = false;
  }
}
const go = (d) => {
  const i = props.index + d;
  if (i >= 0 && i < props.items.length) emit("go", i);
};

// ---------- details shown ----------
const kind = computed(() => {
  const d = detail.value || item.value;
  if (!d) return "";
  if (d.type === "video") return `Video · ${formatDuration(d.duration)}`;
  return d.type === "live" ? "Live Photo" : "Photo";
});
const named = computed(() => [...new Set((detail.value?.faces || []).filter((f) => f.name).map((f) => f.name))]);
const unnamed = computed(() => (detail.value?.faces || []).filter((f) => !f.name).length);
const needsRestore = computed(() => (detail.value?.files || []).some((f) => f.status === "archived"));
const STATUS = { restoring: "Restoring…", archived: "In deep storage", in_icloud: "Still in iCloud" };

// ---------- info panel (remembered on this device) ----------
const INFO_KEY = "keepsake.viewer.info";
const readInfo = () => {
  try {
    const v = localStorage.getItem(INFO_KEY);
    return v === null ? window.matchMedia("(min-width: 900px)").matches : v === "1";
  } catch {
    return false;
  }
};
const showInfo = ref(readInfo());
watch(showInfo, (v) => {
  try {
    localStorage.setItem(INFO_KEY, v ? "1" : "0");
  } catch { /* private mode */ }
});

// ---------- controls fade out while you look ----------
const chrome = ref(true);
let hideTimer = null;
function wake() {
  chrome.value = true;
  clearTimeout(hideTimer);
  hideTimer = setTimeout(() => { if (!picking.value && zoom.scale === 1) chrome.value = false; }, 3000);
}

// ---------- carousel: swipe, slide, zoom, pan ----------
// The previous and next photos sit beside the current one. A swipe drags them in; letting go glides to the next
// photo (a quick flick is enough). While a slide is moving, nothing else can start one, so photos can't be skipped.
const GAP = 16;            // px between photos while sliding
const SLIDE_MS = 300;
const stage = ref(null);
const zoom = reactive({ scale: 1, x: 0, y: 0 });
const track = reactive({ x: 0, y: 0, anim: false, sliding: false, dragging: false });
const loaded = reactive(new Set()); // preview addresses that have finished loading

const panes = computed(() => [-1, 0, 1].map((d) => ({ d, it: props.items[props.index + d] })).filter((p) => p.it));
const fullFor = (it) => it.preview_url || (it.id === item.value?.id ? detail.value?.preview_url : "") || "";

function resetZoom() {
  zoom.scale = 1;
  zoom.x = 0;
  zoom.y = 0;
}
function toggleZoom(clientX, clientY) {
  if (zoom.scale > 1 || item.value?.type === "video") {
    resetZoom();
    return;
  }
  const r = stage.value.getBoundingClientRect();
  zoom.scale = 2.5;
  // keep the tapped point under the finger
  zoom.x = (r.left + r.width / 2 - clientX) * (zoom.scale - 1);
  zoom.y = (r.top + r.height / 2 - clientY) * (zoom.scale - 1);
}

let slideTimer = null;
function slide(dir) {
  if (track.sliding || zoom.scale > 1) return;
  const target = props.index + dir;
  if (target < 0 || target >= props.items.length) {
    snapBack();
    return;
  }
  const w = stage.value?.clientWidth || window.innerWidth;
  track.sliding = true;
  track.anim = true;
  track.x = -dir * (w + GAP);
  track.y = 0;
  clearTimeout(slideTimer);
  slideTimer = setTimeout(() => {
    emit("go", target);
    slideTimer = setTimeout(finishSlide, 400); // safety net if the photo didn't change
  }, SLIDE_MS);
}
function finishSlide() {
  // the photo changed: the pane that slid in is now the middle one, so put the track back without animating
  clearTimeout(slideTimer);
  track.anim = false;
  track.x = 0;
  track.y = 0;
  requestAnimationFrame(() => requestAnimationFrame(() => { track.sliding = false; }));
}
function snapBack() {
  track.anim = true;
  track.x = 0;
  track.y = 0;
  setTimeout(() => { track.anim = false; }, SLIDE_MS);
}

let start = null;
let lastTap = 0;
let samples = [];
function down(e) {
  if (e.button > 0 || e.target.closest("button, a, video") || track.sliding) return;
  start = { x: e.clientX, y: e.clientY, zx: zoom.x, zy: zoom.y };
  samples = [{ x: e.clientX, t: e.timeStamp }];
  track.anim = false;
  track.dragging = true;
  stage.value.setPointerCapture?.(e.pointerId);
}
function move(e) {
  wake();
  if (!start) return;
  const dx = e.clientX - start.x;
  const dy = e.clientY - start.y;
  samples.push({ x: e.clientX, t: e.timeStamp });
  if (samples.length > 5) samples.shift();
  if (zoom.scale > 1) {
    zoom.x = start.zx + dx;
    zoom.y = start.zy + dy;
    return;
  }
  const vertical = Math.abs(dy) > Math.abs(dx) && dy > 0 && e.pointerType !== "mouse";
  if (vertical) {
    track.x = 0;
    track.y = dy; // swipe down to close (touch)
  } else {
    const edge = (dx > 0 && props.index === 0) || (dx < 0 && props.index === props.items.length - 1);
    track.x = edge ? dx * 0.3 : dx; // stretch at the first and last photo
    track.y = 0;
  }
}
function up(e) {
  if (!start) return;
  const dx = e.clientX - start.x;
  const dy = e.clientY - start.y;
  const moved = Math.hypot(dx, dy) > 10;
  track.dragging = false;
  const first = samples[0];
  const velocity = first ? (e.clientX - first.x) / Math.max(1, e.timeStamp - first.t) : 0; // px per ms
  start = null;
  if (zoom.scale > 1) return;
  if (moved) {
    const w = stage.value?.clientWidth || window.innerWidth;
    if (track.y > 110) emit("close");
    else if (Math.abs(dx) > Math.abs(dy) && (Math.abs(dx) > w * 0.2 || (Math.abs(velocity) > 0.35 && Math.abs(dx) > 25))) slide(dx < 0 ? 1 : -1);
    else snapBack();
    return;
  }
  const now = Date.now();
  if (now - lastTap < 300) {
    toggleZoom(e.clientX, e.clientY);
    lastTap = 0;
  } else {
    lastTap = now;
    if (e.pointerType !== "mouse") setTimeout(() => { if (lastTap === now) chrome.value = !chrome.value; }, 300);
  }
}
const trackStyle = computed(() => ({ transform: `translate3d(${track.x}px, ${track.y}px, 0)` }));
const zoomStyle = computed(() => (zoom.scale > 1 ? { transform: `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.scale})` } : null));
const paneStyle = (d) => ({ transform: `translateX(calc(${d * 100}% + ${d * GAP}px))` });
const backdropStyle = computed(() => (track.y ? { opacity: Math.max(0.2, 1 - track.y / 400) } : {}));

// ---------- filmstrip ----------
const strip = ref(null);
const stripItems = computed(() => {
  const from = Math.max(0, props.index - 20);
  return props.items.slice(from, props.index + 21).map((it, k) => ({ it, i: from + k }));
});
async function scrollFilmstrip() {
  await nextTick();
  const el = strip.value?.querySelector(".frame.current");
  el?.scrollIntoView({ block: "nearest", inline: "center", behavior: "smooth" });
}

// ---------- when the photo changes (after everything it uses is set up) ----------
watch(() => item.value?.id, () => {
  playingLive.value = false;
  if (track.sliding) finishSlide();
  resetZoom();
  load();
  preload();
  scrollFilmstrip();
}, { immediate: true });

// ---------- keyboard ----------
function onKey(e) {
  if (picking.value) return;
  if (e.key === "Escape") (zoom.scale > 1 ? resetZoom() : emit("close"));
  else if (e.key === "ArrowLeft") slide(-1);
  else if (e.key === "ArrowRight") slide(1);
  else if (e.key === "f") toggleFav();
  else if (e.key === "i") showInfo.value = !showInfo.value;
  else if ((e.key === "Delete" || e.key === "Backspace") && props.manage && session.admin && place.value !== "deleted") act("delete");
  else return;
  wake();
}
onMounted(() => {
  document.addEventListener("keydown", onKey);
  document.body.style.overflow = "hidden";
  wake();
});
onBeforeUnmount(() => {
  document.removeEventListener("keydown", onKey);
  document.body.style.overflow = "";
  clearTimeout(hideTimer);
});
</script>

<template>
  <div v-if="item" class="viewer" :class="{ 'with-info': showInfo, 'chrome-off': !chrome }" role="dialog" aria-modal="true"
    :aria-label="formatLongDate(item.taken_at)" @mousemove="wake">
    <div class="backdrop" :style="backdropStyle"></div>

    <div ref="stage" class="stage" :class="{ zoomed: zoom.scale > 1 }" @pointerdown="down" @pointermove="move" @pointerup="up"
      @pointercancel="up" @dblclick.prevent>
      <div class="track" :class="{ anim: track.anim }" :style="trackStyle">
        <div v-for="p in panes" :key="p.it.id" class="pane" :class="{ current: p.d === 0 }" :style="paneStyle(p.d)" :aria-hidden="p.d !== 0">
          <div class="picture" :class="{ zooming: p.d === 0 && !track.dragging }" :style="p.d === 0 ? zoomStyle : null">
            <video v-if="p.d === 0 && p.it.type === 'video' && detail?.video_url" :key="'v' + p.it.id" :src="detail.video_url"
              :poster="fullFor(p.it)" controls autoplay playsinline preload="metadata"></video>
            <template v-else>
              <!-- the thumbnail is already in the browser from the grid: instant, then the sharp preview fades in over it -->
              <img class="layer under" :class="{ gone: loaded.has(fullFor(p.it)) }" :src="p.it.thumb_url" alt="" draggable="false" />
              <img v-if="fullFor(p.it)" class="layer full" :class="{ shown: loaded.has(fullFor(p.it)) }" :src="fullFor(p.it)"
                :alt="p.d === 0 ? formatLongDate(p.it.taken_at) : ''" draggable="false" decoding="async" @load="loaded.add(fullFor(p.it))" />
              <video v-if="p.d === 0 && playingLive && detail?.video_url" :key="'l' + p.it.id" class="layer live" :src="detail.video_url"
                autoplay muted playsinline @ended="playingLive = false"></video>
            </template>
          </div>
        </div>
      </div>
      <button v-if="item.type === 'live' && detail?.video_url && !playingLive" class="pill live-btn" @click="playingLive = true">
        <span aria-hidden="true">◉</span> LIVE</button>
    </div>

    <!-- top bar -->
    <header class="bar top">
      <button class="round" aria-label="Close" title="Close (Esc)" @click="emit('close')">
        <svg viewBox="0 0 24 24" width="20" height="20"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" /></svg>
      </button>
      <div class="title">
        <b class="long">{{ formatLongDate(item.taken_at) }}</b>
        <b class="short">{{ formatDate(item.taken_at) }}</b>
        <span>{{ formatTime(item.taken_at) }} · {{ kind }}<template v-if="items.length > 1"> · {{ index + 1 }} of {{ items.length }}</template></span>
      </div>
      <div class="tools">
        <button class="round" :class="{ on: item.fav }" :aria-pressed="item.fav" :title="item.fav ? 'Unfavourite (F)' : 'Favourite (F)'" @click="toggleFav">
          <svg viewBox="0 0 24 24" width="20" height="20"><path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"
            :fill="item.fav ? 'currentColor' : 'none'" stroke="currentColor" stroke-width="2" stroke-linejoin="round" /></svg>
        </button>
        <button class="round" title="Add to album" aria-label="Add to album" @click="picking = true">
          <svg viewBox="0 0 24 24" width="20" height="20"><rect x="3" y="5" width="14" height="14" rx="2.5" fill="none" stroke="currentColor" stroke-width="2" />
            <path d="M20 8v12a1 1 0 0 1-1 1H7" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
            <path d="M10 9v6M7 12h6" stroke="currentColor" stroke-width="2" stroke-linecap="round" /></svg>
        </button>
        <template v-if="manage">
          <button v-if="place === 'library'" class="round" title="Hide" aria-label="Hide" @click="act('hide')">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M3 3l18 18M10.6 5.1A10 10 0 0 1 12 5c5 0 9 4.5 10 7a13 13 0 0 1-3 4M6.6 6.6C4.2 8 2.6 10.3 2 12c1 2.5 5 7 10 7a9.8 9.8 0 0 0 4.4-1M9.9 9.9a3 3 0 0 0 4.2 4.2" /></svg>
          </button>
          <button v-else-if="place === 'hidden'" class="round" title="Unhide" aria-label="Unhide" @click="act('unhide')">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round">
              <path d="M2 12c1-2.5 5-7 10-7s9 4.5 10 7c-1 2.5-5 7-10 7S3 14.5 2 12z" /><circle cx="12" cy="12" r="3" /></svg>
          </button>
          <button v-else class="round" title="Recover" aria-label="Recover" @click="act('recover')">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M4 12a8 8 0 1 0 2.3-5.7L4 8.6" /><path d="M4 4v4.6h4.6" /></svg>
          </button>
          <button v-if="session.admin && place !== 'deleted'" class="round" title="Delete (Del)" aria-label="Delete" @click="act('delete')">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3" /></svg>
          </button>
          <button v-else-if="place === 'deleted'" class="round danger" title="Erase for good" aria-label="Erase for good" @click="erase">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M4 7h16M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3M10 11l4 6M14 11l-4 6" /></svg>
          </button>
        </template>
        <button class="round" :class="{ on: showInfo }" :aria-pressed="showInfo" title="Details (I)" aria-label="Details" @click="showInfo = !showInfo">
          <svg viewBox="0 0 24 24" width="20" height="20"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2" />
            <path d="M12 11v6M12 7.5v.5" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" /></svg>
        </button>
      </div>
    </header>

    <button v-if="index > 0" class="nav prev" aria-label="Previous" title="Previous (←)" @click="slide(-1)">
      <svg viewBox="0 0 24 24" width="26" height="26"><path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" /></svg>
    </button>
    <button v-if="index < items.length - 1" class="nav next" aria-label="Next" title="Next (→)" @click="slide(1)">
      <svg viewBox="0 0 24 24" width="26" height="26"><path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" /></svg>
    </button>

    <!-- filmstrip -->
    <nav v-if="items.length > 1" ref="strip" class="bar strip" aria-label="Nearby photos">
      <button v-for="{ it, i } in stripItems" :key="it.id" class="frame" :class="{ current: i === index }" :aria-label="formatLongDate(it.taken_at)"
        :aria-current="i === index" @click="emit('go', i)">
        <img :src="it.thumb_url" alt="" loading="lazy" draggable="false" />
      </button>
    </nav>

    <!-- details -->
    <aside v-if="showInfo" class="info" aria-label="Details">
      <div class="grab" aria-hidden="true"></div>
      <h2>{{ formatLongDate(item.taken_at) }}</h2>
      <p class="meta">{{ formatTime(item.taken_at) }} · {{ kind }}</p>

      <dl class="facts">
        <div><dt>From</dt><dd>{{ accountName(item.account) }}'s iCloud</dd></div>
        <div v-if="detail?.camera"><dt>Camera</dt><dd>{{ detail.camera }}</dd></div>
        <div v-if="detail?.gps"><dt>Place</dt><dd>
          <a :href="`https://maps.google.com/?q=${detail.gps.lat},${detail.gps.lon}`" target="_blank" rel="noopener">Open in Maps ↗</a></dd></div>
        <div v-if="item.w && item.h"><dt>Size</dt><dd>{{ item.w }} × {{ item.h }}</dd></div>
      </dl>

      <section v-if="detail?.collections?.length" class="block">
        <h3>Media type</h3>
        <div class="chips">
          <RouterLink v-for="c in detail.collections" :key="c.id" class="chip" :to="`/collections/${c.id}`">{{ c.name }}</RouterLink>
        </div>
      </section>

      <section v-if="named.length || unnamed" class="block">
        <h3>People</h3>
        <div class="chips">
          <button v-for="n in named" :key="n" class="chip" @click="router.push({ name: 'photos', query: { q: n } })">{{ n }}</button>
          <RouterLink v-if="unnamed" class="chip muted" to="/people">{{ unnamed }} not named yet</RouterLink>
        </div>
      </section>

      <section v-if="albumId" class="block">
        <button class="btn small ghost danger" @click="removeFromAlbum">Remove from this album</button>
      </section>

      <p v-if="item.type === 'video' && detail && !detail.video_url" class="note">This video doesn't have a playable copy yet. Get the original to watch it.</p>

      <section class="block">
        <h3>Originals</h3>
        <p v-if="!detail" class="meta">Loading…</p>
        <template v-else>
          <div v-for="f in detail.files" :key="f.name" class="file">
            <span class="name">{{ f.name }}<span v-if="f.size" class="size"> · {{ formatBytes(f.size) }}</span></span>
            <a v-if="f.url" :href="f.url" download>Download</a>
            <span v-else class="status">{{ STATUS[f.status] || f.status }}</span>
          </div>
          <template v-if="needsRestore">
            <button class="btn primary small" :disabled="restoring" @click="restore">{{ restoring ? "Requesting…" : "Get originals" }}</button>
            <p class="note">Originals are kept in deep storage. They're ready to download within 12 hours and stay available for 7 days.</p>
          </template>
          <p v-if="detail.archived === false" class="note">This recent photo isn't archived yet: it's still in iCloud, and it's archived once it's older than your "Keep in iCloud" setting.</p>
        </template>
      </section>
    </aside>

    <AlbumPicker v-if="picking" :item-ids="[item.id]" @close="picking = false" />
  </div>
</template>

<style scoped>
.viewer { position: fixed; inset: 0; z-index: 45; color: #f2ede8; --panel: 360px; overscroll-behavior: contain; animation: viewer-in 0.24s ease; }
@keyframes viewer-in { from { opacity: 0; } }
.viewer .track { animation: photo-in 0.28s cubic-bezier(0.22, 0.8, 0.24, 1); }
@keyframes photo-in { from { transform: scale(0.94); } }
@media (prefers-reduced-motion: reduce) { .viewer, .viewer .track { animation: none; } }
.backdrop { position: absolute; inset: 0; background: #070605; }
.stage { position: absolute; inset: 0; display: grid; place-items: center; overflow: hidden; touch-action: none; cursor: default;
  user-select: none; -webkit-user-select: none; }
.stage.zoomed { cursor: grab; }
@media (min-width: 900px) { .with-info .stage { right: var(--panel); } }
.track { position: absolute; inset: 0; will-change: transform; }
.track.anim { transition: transform 0.3s cubic-bezier(0.22, 0.8, 0.24, 1); }
.pane { position: absolute; inset: 0; }
.picture { position: relative; width: 100%; height: 100%; }
.picture.zooming { transition: transform 0.25s ease; }
.layer { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; pointer-events: none; }
.under { filter: blur(6px) saturate(1.05); transition: opacity 0.2s ease 0.22s; }
.under.gone { opacity: 0; } /* once the sharp version is in, so the blur doesn't glow around its edges */
.full { opacity: 0; transition: opacity 0.22s ease; }
.full.shown { opacity: 1; }
video { width: 100%; height: 100%; object-fit: contain; background: transparent; }
.live { object-fit: contain; }
.pill { position: absolute; left: 16px; bottom: calc(96px + env(safe-area-inset-bottom)); border: 0; border-radius: 999px; padding: 6px 12px;
  font: inherit; font-size: 12px; font-weight: 800; letter-spacing: 0.04em; color: #fff; background: rgba(20, 17, 15, 0.6);
  backdrop-filter: blur(10px); cursor: pointer; transition: opacity 0.3s; }

/* bars fade out while you look */
.bar, .nav, .pill { transition: opacity 0.3s ease, transform 0.3s ease; }
.chrome-off .bar, .chrome-off .nav, .chrome-off .pill { opacity: 0; pointer-events: none; }
.chrome-off .top { transform: translateY(-8px); }
.chrome-off .strip { transform: translateY(8px); }

.top { position: absolute; top: 0; left: 0; right: 0; display: flex; align-items: center; gap: 12px;
  padding: max(10px, env(safe-area-inset-top)) 12px 28px; background: linear-gradient(rgba(0, 0, 0, 0.6), transparent); }
@media (min-width: 900px) { .with-info .top { right: var(--panel); } }
.title { flex: 1; min-width: 0; display: grid; line-height: 1.25; }
.title b { font-family: var(--font-display); font-size: 17px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.title span { font-size: 12px; color: rgba(242, 237, 232, 0.72); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tools { display: flex; gap: 6px; }
.title .short { display: none; }
@media (max-width: 480px) { /* six buttons on a phone: smaller, and a short date */
  .tools { gap: 2px; }
  .tools .round { width: 36px; height: 36px; }
  .title .long { display: none; }
  .title .short { display: block; }
}
.round { width: 40px; height: 40px; border-radius: 50%; border: 0; display: grid; place-items: center; color: #f2ede8;
  background: rgba(255, 255, 255, 0.1); backdrop-filter: blur(10px); cursor: pointer; transition: background 0.15s; }
.round:hover { background: rgba(255, 255, 255, 0.2); }
.round.on, .round.danger { color: #ff8f7a; }
.round:focus-visible, .nav:focus-visible, .frame:focus-visible { outline: 2px solid #f0956e; outline-offset: 2px; }

.nav { position: absolute; top: 50%; margin-top: -28px; width: 48px; height: 56px; border: 0; border-radius: 14px; display: grid; place-items: center;
  color: #fff; background: rgba(255, 255, 255, 0.08); backdrop-filter: blur(10px); cursor: pointer; }
.nav:hover { background: rgba(255, 255, 255, 0.18); }
.prev { left: 14px; }
.next { right: 14px; }
@media (min-width: 900px) { .with-info .next { right: calc(var(--panel) + 14px); } }
@media (hover: none) { .nav { display: none; } }

.strip { position: absolute; left: 0; right: 0; bottom: 0; display: flex; gap: 4px; padding: 28px 12px max(12px, env(safe-area-inset-bottom));
  overflow-x: auto; scrollbar-width: none; background: linear-gradient(transparent, rgba(0, 0, 0, 0.6)); justify-content: safe center; }
.strip::-webkit-scrollbar { display: none; }
@media (min-width: 900px) { .with-info .strip { right: var(--panel); } }
.frame { flex: none; width: 44px; height: 56px; padding: 0; border: 0; border-radius: 8px; overflow: hidden; cursor: pointer; opacity: 0.55;
  background: #222; transition: opacity 0.15s, transform 0.15s, width 0.2s; }
.frame img { width: 100%; height: 100%; object-fit: cover; }
.frame:hover { opacity: 0.9; }
.frame.current { opacity: 1; width: 64px; box-shadow: 0 0 0 2px #f2ede8; }

/* details: side panel on wide screens, bottom sheet on phones */
.info { position: absolute; z-index: 2; right: 0; bottom: 0; left: 0; max-height: 62dvh; overflow-y: auto; background: #16130f;
  border-radius: 20px 20px 0 0; padding: 8px 20px max(20px, env(safe-area-inset-bottom)); box-shadow: 0 -10px 40px rgba(0, 0, 0, 0.5);
  animation: rise 0.22s ease; }
@media (min-width: 900px) {
  .info { top: 0; left: auto; width: var(--panel); max-height: none; border-radius: 0; border-left: 1px solid #2a241f; padding: 22px;
    box-shadow: none; animation: slide 0.22s ease; }
  .grab { display: none; }
}
@keyframes rise { from { transform: translateY(30px); opacity: 0; } }
@keyframes slide { from { transform: translateX(30px); opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .info { animation: none; } .full, .picture, .track.anim { transition: none; } }
.grab { width: 40px; height: 4px; border-radius: 4px; background: #4a413a; margin: 2px auto 14px; }
h2 { font-family: var(--font-display); font-size: 22px; margin: 0 0 2px; }
h3 { font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em; color: #a3958a; margin: 0 0 8px; }
.meta { color: #a3958a; font-size: 13px; margin: 0 0 14px; }
.facts { margin: 0 0 6px; display: grid; gap: 8px; }
.facts div { display: grid; grid-template-columns: 76px 1fr; gap: 10px; font-size: 14px; }
.facts dt { color: #a3958a; }
.facts dd { margin: 0; }
.facts a, .file a { color: #f0956e; font-weight: 600; text-decoration: none; }
.block { border-top: 1px solid #2a241f; padding-top: 14px; margin-top: 14px; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chip { border: 1px solid #3a322c; background: #221d19; color: #f2ede8; padding: 5px 12px; border-radius: 999px; font: inherit; font-size: 13px;
  text-decoration: none; cursor: pointer; }
.chip.muted { color: #a3958a; }
.file { display: flex; justify-content: space-between; gap: 10px; font-size: 13px; padding: 6px 0; }
.name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.size, .status { color: #a3958a; }
.block .btn { margin-top: 8px; }
.note { font-size: 12px; color: #a3958a; margin: 10px 0 0; line-height: 1.45; }
</style>
