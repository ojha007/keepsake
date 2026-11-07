<script setup>
// Full-screen viewer: photo or video, details, people, favourite, albums, and getting originals back.
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { api } from "../lib/api.js";
import { formatBytes, formatDuration, formatLongDate, formatTime } from "../lib/format.js";
import { accountName, toast, toastError } from "../lib/session.js";
import AlbumPicker from "./AlbumPicker.vue";

const props = defineProps({
  items: { type: Array, required: true },
  index: { type: Number, required: true },
  albumId: { type: String, default: null }, // set when viewing inside an album
});
const emit = defineEmits(["close", "go", "removed"]);
const router = useRouter();
const picking = ref(false);
const playingLive = ref(false);

const item = computed(() => props.items[props.index]);
const detail = ref(null);
const restoring = ref(false);

async function load() {
  const it = item.value;
  if (!it) return;
  detail.value = null;
  try {
    const d = await api.item(it.id);
    if (item.value?.id === it.id) detail.value = d;
  } catch (err) {
    toastError(err);
  }
}
watch(() => item.value?.id, () => { playingLive.value = false; load(); }, { immediate: true });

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

async function removeFromAlbum() {
  try {
    await api.removeFromAlbum(props.albumId, item.value.id);
    toast("Removed from album");
    emit("removed", item.value.id);
  } catch (err) {
    toastError(err);
  }
}

const kind = computed(() => {
  const d = detail.value || item.value;
  if (!d) return "";
  if (d.type === "video") return `Video ${formatDuration(d.duration)}`;
  return d.type === "live" ? "Live Photo" : "Photo";
});
const named = computed(() => [...new Set((detail.value?.faces || []).filter((f) => f.name).map((f) => f.name))]);
const unnamed = computed(() => (detail.value?.faces || []).filter((f) => !f.name).length);
const needsRestore = computed(() => (detail.value?.files || []).some((f) => f.status === "archived"));

async function restore() {
  restoring.value = true;
  try {
    const r = await api.restore(item.value.id);
    toast(r.message);
    await load();
  } catch (err) {
    toastError(err);
  } finally {
    restoring.value = false;
  }
}

function searchFor(name) {
  router.push({ name: "photos", query: { q: name } });
}

function onKey(e) {
  if (e.key === "Escape") emit("close");
  if (e.key === "ArrowLeft") emit("go", props.index - 1);
  if (e.key === "ArrowRight") emit("go", props.index + 1);
}
let touchX = null;
const onTouchStart = (e) => { touchX = e.touches[0].clientX; };
function onTouchEnd(e) {
  if (touchX == null) return;
  const dx = e.changedTouches[0].clientX - touchX;
  touchX = null;
  if (Math.abs(dx) > 50) emit("go", props.index + (dx < 0 ? 1 : -1));
}
onMounted(() => { document.addEventListener("keydown", onKey); document.body.style.overflow = "hidden"; });
onBeforeUnmount(() => { document.removeEventListener("keydown", onKey); document.body.style.overflow = ""; });
</script>

<template>
  <div v-if="item" class="viewer" role="dialog" aria-modal="true" :aria-label="formatLongDate(item.taken_at)">
    <button class="icon-btn close" aria-label="Close" @click="emit('close')">×</button>
    <button v-if="index > 0" class="icon-btn nav prev" aria-label="Previous" @click="emit('go', index - 1)">‹</button>
    <button v-if="index < items.length - 1" class="icon-btn nav next" aria-label="Next" @click="emit('go', index + 1)">›</button>

    <div class="stage" @touchstart.passive="onTouchStart" @touchend="onTouchEnd">
      <video v-if="item.type === 'video' && detail?.video_url" :key="'v' + item.id" :src="detail.video_url" :poster="detail.preview_url"
        controls playsinline preload="metadata"></video>
      <video v-else-if="playingLive && detail?.video_url" :key="'l' + item.id" :src="detail.video_url" autoplay muted playsinline
        @ended="playingLive = false"></video>
      <img v-else :key="item.id" :src="detail?.preview_url || item.thumb_url" :alt="formatLongDate(item.taken_at)" />
      <button v-if="item.type === 'live' && detail?.video_url && !playingLive" class="live-btn" @click="playingLive = true">◉ LIVE</button>
    </div>

    <aside class="info">
      <h2>{{ formatLongDate(item.taken_at) }}</h2>
      <p class="meta">
        {{ formatTime(item.taken_at) }} · {{ kind }} · {{ accountName(item.account) }}
        <template v-if="detail?.camera"> · {{ detail.camera }}</template>
        <template v-if="detail?.gps"> · <a :href="`https://maps.google.com/?q=${detail.gps.lat},${detail.gps.lon}`" target="_blank" rel="noopener">Map</a></template>
      </p>

      <div class="actions">
        <button class="act" :class="{ on: item.fav }" :aria-pressed="item.fav" @click="toggleFav">{{ item.fav ? "♥" : "♡" }} Favourite</button>
        <button class="act" @click="picking = true">＋ Add to album</button>
        <button v-if="albumId" class="act" @click="removeFromAlbum">Remove from album</button>
      </div>

      <div v-if="named.length || unnamed" class="chips">
        <button v-for="n in named" :key="n" class="chip" @click="searchFor(n)">{{ n }}</button>
        <RouterLink v-if="unnamed" class="chip" to="/people">{{ unnamed }} unnamed</RouterLink>
      </div>

      <p v-if="item.type === 'video' && detail && !detail.video_url" class="note">This video doesn't have a playable preview yet. Get the original to watch it.</p>

      <div v-if="detail" class="files">
        <h3>Originals</h3>
        <div v-for="f in detail.files" :key="f.name" class="file">
          <span class="name">{{ f.name }}<span v-if="f.size" class="size"> · {{ formatBytes(f.size) }}</span></span>
          <a v-if="f.url" :href="f.url" download>Download</a>
          <span v-else class="status">{{ { restoring: "Restoring…", archived: "In deep storage", in_icloud: "Still in iCloud" }[f.status] || f.status }}</span>
        </div>
        <template v-if="needsRestore">
          <button class="btn primary small" :disabled="restoring" @click="restore">{{ restoring ? "Requesting…" : "Get originals" }}</button>
          <p class="note">Originals are kept in deep storage. They're ready to download within 12 hours and stay available for 7 days.</p>
        </template>
        <p v-if="detail.archived === false" class="note">This recent photo isn't archived yet. It's still in iCloud and gets archived once it's older than your "Keep in iCloud" setting.</p>
      </div>
      <p v-else class="meta">Loading…</p>
    </aside>
    <AlbumPicker v-if="picking" :item-ids="[item.id]" @close="picking = false" />
  </div>
</template>

<style scoped>
.viewer { position: fixed; inset: 0; z-index: 40; background: #000; color: #eee; display: grid; grid-template-rows: 1fr auto; }
@media (min-width: 900px) { .viewer { grid-template-columns: 1fr 360px; grid-template-rows: 1fr; } }
.stage { display: grid; place-items: center; overflow: hidden; min-height: 0; touch-action: pan-y; }
.stage { position: relative; }
.stage img, .stage video { max-width: 100%; max-height: 100%; object-fit: contain; }
.live-btn { position: absolute; left: 12px; bottom: 12px; border: 0; border-radius: 999px; padding: 5px 12px; font-size: 12px; font-weight: 700;
  color: #fff; background: rgba(0, 0, 0, 0.55); }
.actions { display: flex; flex-wrap: wrap; gap: 6px; margin: 4px 0 12px; }
.act { border: 1px solid #3a322c; background: #241f1b; color: #f2ebe3; padding: 6px 12px; border-radius: 999px; font-size: 13px; }
.act.on { color: #ff8a7a; border-color: #6b3a32; }
.icon-btn { color: #fff; background: rgba(0, 0, 0, 0.45); }
.close { position: absolute; top: max(8px, env(safe-area-inset-top)); left: 8px; z-index: 2; }
.nav { position: absolute; top: 45%; z-index: 2; }
.prev { left: 8px; }
.next { right: 8px; }
@media (min-width: 900px) { .next { right: 368px; } }
@media (hover: none) { .nav { display: none; } }
.info { background: #171412; padding: 18px; padding-bottom: max(18px, env(safe-area-inset-bottom)); overflow-y: auto; max-height: 44dvh; }
@media (min-width: 900px) { .info { max-height: none; border-left: 1px solid #2c2622; } }
h2 { font-family: var(--font-display); font-size: 20px; margin: 0 0 2px; }
h3 { font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em; color: #a89a8c; margin: 0 0 6px; }
.meta { color: #a89a8c; font-size: 13px; margin: 0 0 12px; }
.meta a, .file a { color: #f0956e; font-weight: 600; }
.cap { text-transform: capitalize; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0 14px; }
.chip { border: 1px solid #3a322c; background: #241f1b; color: #f2ebe3; padding: 4px 11px; border-radius: 999px; font-size: 13px; text-decoration: none; }
.files { border-top: 1px solid #2c2622; padding-top: 12px; }
.file { display: flex; justify-content: space-between; gap: 10px; font-size: 13px; padding: 5px 0; }
.name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.size, .status { color: #a89a8c; }
.files .btn { margin-top: 8px; }
.note { font-size: 12px; color: #a89a8c; margin: 8px 0 0; }
</style>
