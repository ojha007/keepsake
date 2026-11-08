<script setup>
// Full-screen viewer for a shared album: photo or video, previous/next (buttons, arrow keys, swipe), download.
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { downloadFiles } from "../lib/download.js";
import { formatLongDate, formatTime } from "../lib/format.js";

const props = defineProps({
  items: { type: Array, required: true },
  index: { type: Number, required: true },
  fileFor: { type: Function, required: true }, // item -> {name, url}
});
const emit = defineEmits(["close", "go"]);
const item = computed(() => props.items[props.index]);
const playingLive = ref(false);
const saving = ref(false);
watch(() => props.index, () => { playingLive.value = false; });

const go = (d) => {
  const i = props.index + d;
  if (i >= 0 && i < props.items.length) emit("go", i);
};
const onKey = (e) => {
  if (e.key === "Escape") emit("close");
  else if (e.key === "ArrowLeft") go(-1);
  else if (e.key === "ArrowRight") go(1);
};
let startX = null;
const down = (e) => { startX = e.clientX; };
const up = (e) => {
  if (startX !== null && Math.abs(e.clientX - startX) > 60) go(e.clientX < startX ? 1 : -1);
  startX = null;
};
onMounted(() => {
  document.addEventListener("keydown", onKey);
  document.body.style.overflow = "hidden";
});
onBeforeUnmount(() => {
  document.removeEventListener("keydown", onKey);
  document.body.style.overflow = "";
});

async function save() {
  saving.value = true;
  try {
    await downloadFiles([props.fileFor(item.value)], "");
  } catch (err) {
    window.alert(err.message);
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <div class="viewer" role="dialog" aria-modal="true" :aria-label="formatLongDate(item.taken_at)">
    <header>
      <button class="ctl" aria-label="Close" @click="emit('close')">×</button>
      <div class="when"><b>{{ formatLongDate(item.taken_at) }}</b><span>{{ formatTime(item.taken_at) }}</span></div>
      <button class="ctl dl" :disabled="saving" @click="save">{{ saving ? "Saving…" : "Download" }}</button>
    </header>
    <div class="stage" @pointerdown="down" @pointerup="up">
      <video v-if="item.type === 'video' && item.video_url" :key="'v' + item.id" :src="item.video_url" :poster="item.preview_url"
        controls autoplay playsinline></video>
      <video v-else-if="playingLive && item.video_url" :key="'l' + item.id" :src="item.video_url" autoplay muted playsinline
        @ended="playingLive = false"></video>
      <img v-else :key="item.id" :src="item.preview_url" alt="" />
      <button v-if="item.type === 'live' && item.video_url && !playingLive" class="live" @click="playingLive = true">▶ LIVE</button>
    </div>
    <button v-if="index > 0" class="nav prev" aria-label="Previous" @click="go(-1)">‹</button>
    <button v-if="index < items.length - 1" class="nav next" aria-label="Next" @click="go(1)">›</button>
  </div>
</template>

<style scoped>
.viewer { position: fixed; inset: 0; z-index: 60; background: #000; color: #fff; display: grid; grid-template-rows: auto 1fr; }
header { display: flex; align-items: center; gap: 10px; padding: max(8px, env(safe-area-inset-top)) 10px 8px; }
.when { flex: 1; display: grid; font-size: 14px; }
.when span { color: rgba(255, 255, 255, 0.65); font-size: 12px; }
.ctl { border: 0; background: rgba(255, 255, 255, 0.12); color: #fff; border-radius: 999px; min-width: 40px; height: 40px;
  font-size: 22px; cursor: pointer; }
.ctl.dl { font-size: 14px; padding: 0 14px; }
.stage { position: relative; min-height: 0; min-width: 0; overflow: hidden; display: grid; place-items: center; touch-action: pan-y; }
.stage img, .stage video { display: block; width: auto; height: auto; max-width: 100vw; max-height: calc(100dvh - 64px);
  object-fit: contain; user-select: none; }
.live { position: absolute; left: 14px; top: 10px; border: 0; border-radius: 8px; padding: 4px 9px; font-weight: 700; font-size: 12px;
  background: rgba(0, 0, 0, 0.55); color: #fff; cursor: pointer; }
.nav { position: absolute; top: 50%; transform: translateY(-50%); width: 44px; height: 64px; border: 0; border-radius: 12px;
  background: rgba(255, 255, 255, 0.12); color: #fff; font-size: 34px; cursor: pointer; }
.prev { left: 8px; }
.next { right: 8px; }
@media (hover: none) { .nav { display: none; } }
</style>
