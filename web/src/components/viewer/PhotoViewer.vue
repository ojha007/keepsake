<script setup>
// Full-screen viewer. The thumbnail (already loaded in the grid) shows instantly and the full preview fades in
// over it, so moving between photos never flashes; neighbours' previews are fetched ahead.
// Swipe or arrow keys to move, swipe down (phones) or Esc to close, pinch or double-tap/double-click to zoom,
// drag to pan, press and hold a Live Photo to play it.
// Controls fade out while you look. Details: ⓘ, or swipe the photo up on a phone.
//
// The pieces: useCarousel (gestures), useDetailsPanel, useAutoHide, usePhotoDetail, usePreload, useKeyboard,
// and the ViewerToolbar / ViewerFilmstrip / ViewerDetails components.
import { computed, reactive, ref, toRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import AlbumPicker from "@/components/albums/AlbumPicker.vue";
import Icon from "@/components/ui/Icon.vue";
import ViewerDetails from "@/components/viewer/ViewerDetails.vue";
import ViewerFilmstrip from "@/components/viewer/ViewerFilmstrip.vue";
import Slideshow from "@/components/viewer/Slideshow.vue";
import ViewerToolbar from "@/components/viewer/ViewerToolbar.vue";
import { useAutoHide } from "@/composables/useAutoHide.js";
import { useCarousel } from "@/composables/useCarousel.js";
import { useDetailsPanel } from "@/composables/useDetailsPanel.js";
import { useKeyboard } from "@/composables/useKeyboard.js";
import { useMediaQuery } from "@/composables/useMediaQuery.js";
import { usePhotoDetail } from "@/composables/usePhotoDetail.js";
import { usePreload } from "@/composables/usePreload.js";
import { useScrollLock } from "@/composables/useScrollLock.js";
import { api } from "@/lib/api.js";
import { formatDuration, formatLongDate } from "@/lib/format.js";
import { eraseItems, moveItems } from "@/lib/library.js";
import { download, fileFor, sharePhoto } from "@/lib/share.js";
import { session, toast, toastError } from "@/lib/session.js";
import { useFocusTrap } from "@/composables/useFocusTrap.js";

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
const picking = ref(false);
const showing = ref(false); // the slideshow, from this photo
const share = () => sharePhoto(item.value, detail.value);
function save() {
  const f = fileFor(item.value, detail.value);
  if (f.url) download(f.url, f.name);
}
const restoring = ref(false);
const playingLive = ref(false);
const loaded = reactive(new Set()); // preview addresses that have finished loading

const { detail, load, reload, forget } = usePhotoDetail(item);
const preload = usePreload(toRef(props, "items"), toRef(props, "index"));
const wide = useMediaQuery("(min-width: 900px)");
const info = useDetailsPanel(wide);
const stage = ref(null);
const dialog = ref(null);
useFocusTrap(dialog, { initial: 'button[aria-label="Close"]' });
const carousel = useCarousel({
  stage, index: toRef(props, "index"), count: computed(() => props.items.length),
  onGo: (i) => emit("go", i),
  onClose: () => emit("close"),
  onTap: () => (info.isSheet() ? info.close() : chrome.toggle()), // tapping the photo closes the sheet
  onSwipe: (dir) => {                                             // phones: up opens the details, down closes them
    if (wide.value) return false;
    if (dir === "up") info.open.value = true;
    else if (info.open.value) info.close();
    else return false;
    return true;
  },
  onHold: () => {                                                 // a Live Photo plays while you hold it
    if (item.value?.type !== "live" || !detail.value?.video_url) return false;
    playingLive.value = true;
    return true;
  },
  onHoldEnd: () => { playingLive.value = false; },
  canDismiss: () => !info.isSheet(),
  onActivity: () => chrome.wake(),
  canZoom: () => item.value?.type !== "video",
});
const chrome = useAutoHide(3000, () => !picking.value && carousel.zoom.scale === 1);
useScrollLock();

// ---- what's shown
const place = computed(() => detail.value?.place || props.place);
const kind = computed(() => {
  const d = detail.value || item.value;
  if (!d) return "";
  if (d.type === "video") return `Video · ${formatDuration(d.duration)}`;
  return d.type === "live" ? "Live Photo" : "Photo";
});
const position = computed(() => (props.items.length > 1 ? `${props.index + 1} of ${props.items.length}` : ""));
const panes = computed(() => [-1, 0, 1].map((d) => ({ d, it: props.items[props.index + d] })).filter((p) => p.it));
const fullFor = (it) => it.preview_url || (it.id === item.value?.id ? detail.value?.preview_url : "") || "";

// ---- actions
async function toggleFav() {
  const it = item.value;
  it.fav = !it.fav; // optimistic
  try {
    await api.favorite(it.id, it.fav);
  } catch (err) {
    it.fav = !it.fav;
    toastError(err);
  }
}
// hide / unhide / delete / recover / erase: the photo leaves this list and the viewer moves on to the next one
async function moveOn() {
  const next = props.items[props.index + 1] || props.items[props.index - 1];
  if (next) await router.replace({ query: { ...route.query, photo: next.id } });
  else emit("close");
}
async function act(kind) {
  const id = item.value.id;
  if (await moveItems(kind, props.items, [item.value], moveOn)) forget(id); // its place changed
}
const erase = () => eraseItems(props.items, [item.value], moveOn);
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
    await reload();
  } catch (err) {
    toastError(err);
  } finally {
    restoring.value = false;
  }
}

// ---- when the photo changes
watch(() => item.value?.id, () => {
  playingLive.value = false;
  carousel.photoChanged();
  load();
  preload();
}, { immediate: true });

useKeyboard({
  Escape: () => (carousel.zoom.scale > 1 ? carousel.resetZoom() : emit("close")),
  ArrowLeft: () => carousel.slide(-1),
  ArrowRight: () => carousel.slide(1),
  f: toggleFav,
  i: info.toggle,
  Delete: () => (props.manage && session.admin && place.value !== "deleted" ? act("delete") : false),
  Backspace: () => (props.manage && session.admin && place.value !== "deleted" ? act("delete") : false),
}, { enabled: () => !picking.value && !showing.value, afterAny: chrome.wake });
chrome.wake();
</script>

<template>
  <div v-if="item" ref="dialog" tabindex="-1" class="viewer" :class="{ 'with-info': info.open.value, 'chrome-off': !chrome.visible.value }" role="dialog"
    aria-modal="true" :aria-label="formatLongDate(item.taken_at)" @mousemove="chrome.wake">
    <div class="backdrop" :style="carousel.backdropStyle.value"></div>

    <div ref="stage" class="stage" :class="{ zoomed: carousel.zoom.scale > 1 }" v-on="carousel.handlers" @dblclick.prevent>
      <div class="track" :class="{ anim: carousel.track.anim }" :style="carousel.trackStyle.value">
        <div v-for="p in panes" :key="p.it.id" class="pane" :style="carousel.paneStyle(p.d)" :aria-hidden="p.d !== 0">
          <div class="picture" :class="{ zooming: p.d === 0 && !carousel.track.dragging }" :style="p.d === 0 ? carousel.zoomStyle.value : null">
            <video v-if="p.d === 0 && p.it.type === 'video' && detail?.video_url" :key="'v' + p.it.id" :src="detail.video_url"
              :poster="fullFor(p.it)" controls autoplay playsinline preload="metadata"></video>
            <template v-else>
              <!-- the thumbnail is already in the browser from the grid: instant, then the sharp preview fades in over it -->
              <img class="layer under" :class="{ gone: loaded.has(fullFor(p.it)) }" :src="p.it.thumb_url" alt="" draggable="false" />
              <img v-if="fullFor(p.it)" class="layer full" :class="{ shown: loaded.has(fullFor(p.it)) }" :src="fullFor(p.it)"
                :alt="p.d === 0 ? formatLongDate(p.it.taken_at) : ''" draggable="false" decoding="async" @load="loaded.add(fullFor(p.it))" />
              <video v-if="p.d === 0 && playingLive && detail?.video_url" :key="'l' + p.it.id" class="layer" :src="detail.video_url"
                autoplay muted playsinline @ended="playingLive = false"></video>
            </template>
          </div>
        </div>
      </div>
      <button v-if="item.type === 'live' && detail?.video_url && !playingLive" class="pill" @click="playingLive = true">
        <span aria-hidden="true">◉</span> LIVE</button>
    </div>

    <ViewerToolbar :item="item" :kind="kind" :position="position" :place="place" :manage="manage" :info-open="info.open.value"
      @close="emit('close')" @favourite="toggleFav" @add-to-album="picking = true" @act="act" @erase="erase" @toggle-info="info.toggle"
      :slideshow="items.length > 1" @share="share" @download="save" @slideshow="showing = true" />

    <button v-if="index > 0" class="nav prev" aria-label="Previous" title="Previous (←)" @click="carousel.slide(-1)"><Icon name="prev" :size="26" /></button>
    <button v-if="index < items.length - 1" class="nav next" aria-label="Next" title="Next (→)" @click="carousel.slide(1)"><Icon name="next" :size="26" /></button>

    <ViewerFilmstrip v-if="items.length > 1" :items="items" :index="index" @go="emit('go', $event)" />

    <ViewerDetails v-if="info.open.value" :item="item" :detail="detail" :kind="kind" :album-id="albumId" :restoring="restoring"
      @close="info.close" @restore="restore" @remove-from-album="removeFromAlbum" />

    <AlbumPicker v-if="picking" :item-ids="[item.id]" @close="picking = false" />
    <Slideshow v-if="showing" :items="items" :start="index" @close="showing = false" />
  </div>
</template>

<style scoped>
.viewer:focus { outline: none; }
.viewer { position: fixed; inset: 0; z-index: 45; color: #f2ede8; --panel: 360px; --sheet: 46dvh; overscroll-behavior: contain;
  animation: viewer-in 0.24s ease; }
@keyframes viewer-in { from { opacity: 0; } }
.viewer .track { animation: photo-in 0.28s cubic-bezier(0.22, 0.8, 0.24, 1); }
@keyframes photo-in { from { transform: scale(0.94); } }
.backdrop { position: absolute; inset: 0; background: #070605; }
.stage { position: absolute; inset: 0; display: grid; place-items: center; overflow: hidden; touch-action: none; cursor: default;
  user-select: none; -webkit-user-select: none; }
.stage.zoomed { cursor: grab; }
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
.pill { position: absolute; left: 16px; bottom: calc(96px + env(safe-area-inset-bottom)); border: 0; border-radius: 999px; padding: 6px 12px;
  font: inherit; font-size: 12px; font-weight: 800; letter-spacing: 0.04em; color: #fff; background: rgba(20, 17, 15, 0.6);
  backdrop-filter: blur(10px); cursor: pointer; }

/* bars fade out while you look (.bar is the toolbar's and filmstrip's root) */
.bar, .nav, .pill { transition: opacity 0.3s ease, transform 0.3s ease; }
.chrome-off .bar, .chrome-off .nav, .chrome-off .pill { opacity: 0; pointer-events: none; }
.chrome-off .top { transform: translateY(-8px); }
.chrome-off .strip { transform: translateY(8px); }

.nav { position: absolute; top: 50%; margin-top: -28px; width: 48px; height: 56px; border: 0; border-radius: 14px; display: grid; place-items: center;
  color: #fff; background: rgba(255, 255, 255, 0.08); backdrop-filter: blur(10px); cursor: pointer; }
.nav:hover { background: rgba(255, 255, 255, 0.18); }
.nav:focus-visible { outline: 2px solid #f0956e; outline-offset: 2px; }
.prev { left: 14px; }
.next { right: 14px; }
@media (hover: none) { .nav { display: none; } }

/* with details open: beside the photo on wide screens; on phones the photo moves up above the sheet */
@media (min-width: 900px) {
  .with-info .stage, .with-info .top, .with-info .strip { right: var(--panel); }
  .with-info .next { right: calc(var(--panel) + 14px); }
}
@media (max-width: 899px) {
  .with-info .stage { bottom: var(--sheet); transition: bottom 0.22s ease; }
  .with-info .strip, .with-info .nav { display: none; }
}
@media (prefers-reduced-motion: reduce) { .viewer, .viewer .track { animation: none; } .full, .picture, .track.anim { transition: none; } }
</style>

<style>
/* the viewer's round buttons (here and in its toolbar) */
.viewer .round { width: 40px; height: 40px; border-radius: 50%; border: 0; display: grid; place-items: center; color: #f2ede8;
  background: rgba(255, 255, 255, 0.1); backdrop-filter: blur(10px); cursor: pointer; transition: background 0.15s; }
.viewer .round:hover { background: rgba(255, 255, 255, 0.2); }
.viewer .round.on, .viewer .round.danger { color: #ff8f7a; }
.viewer .round:focus-visible { outline: 2px solid #f0956e; outline-offset: 2px; }
</style>
