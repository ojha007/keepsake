<script setup>
// A full-screen slideshow of a list of photos, from `start`: each fades into the next every few seconds.
// Tap or Space to pause, arrows (or swipe) to move, Esc or × to close. The screen stays on while it plays.
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import Icon from "@/components/ui/Icon.vue";
import { useKeyboard } from "@/composables/useKeyboard.js";
import { useScrollLock } from "@/composables/useScrollLock.js";
import { useWakeLock } from "@/composables/useWakeLock.js";
import { formatLongDate } from "@/lib/format.js";
import { useFocusTrap } from "@/composables/useFocusTrap.js";

const props = defineProps({
  items: { type: Array, required: true },
  start: { type: Number, default: 0 },
  seconds: { type: Number, default: 4 },
});
const emit = defineEmits(["close"]);

const index = ref(Math.max(0, Math.min(props.start, props.items.length - 1)));
const playing = ref(true);
const item = computed(() => props.items[index.value]);
const src = (it) => it?.preview_url || it?.thumb_url;
const ended = computed(() => !playing.value && index.value === props.items.length - 1);
let timer = null;
const dialog = ref(null);
useFocusTrap(dialog, { initial: 'button[aria-label="Pause"], button[aria-label="Play"]' });

function go(d) {
  const next = index.value + d;
  if (next < 0 || next >= props.items.length) {
    if (d > 0) playing.value = false; // the end: stay on the last photo
    return;
  }
  index.value = next;
}
function schedule() {
  clearTimeout(timer);
  if (playing.value) timer = setTimeout(() => { go(1); schedule(); }, props.seconds * 1000);
}
function toggle() {
  playing.value = !playing.value;
  schedule();
}
function step(d) {
  go(d);
  schedule();
}
// the next photo is fetched ahead so it's ready to fade in
watch(index, (i) => { const n = props.items[i + 1]; if (n) new Image().src = src(n); }, { immediate: true });

let x0 = null;
const down = (e) => { x0 = e.clientX; };
function up(e) {
  if (x0 === null) return;
  const dx = e.clientX - x0;
  x0 = null;
  if (Math.abs(dx) > 40) step(dx < 0 ? 1 : -1);
  else toggle();
}

useScrollLock();
useWakeLock(() => playing.value);
useKeyboard({
  Escape: () => emit("close"),
  " ": (e) => { e.preventDefault(); toggle(); },
  ArrowRight: () => step(1),
  ArrowLeft: () => step(-1),
});
onMounted(schedule);
onBeforeUnmount(() => clearTimeout(timer));
</script>

<template>
  <div ref="dialog" tabindex="-1" class="slideshow" role="dialog" aria-modal="true" aria-label="Slideshow">
    <div class="stage" @pointerdown="down" @pointerup="up">
      <Transition name="fade">
        <img :key="item.id" :src="src(item)" :alt="formatLongDate(item.taken_at)" draggable="false" class="photo" />
      </Transition>
    </div>
    <div class="bar">
      <span class="when">{{ formatLongDate(item.taken_at) }} · {{ index + 1 }} of {{ items.length }}</span>
      <button class="round" :aria-label="playing ? 'Pause' : 'Play'" :title="playing ? 'Pause (Space)' : 'Play (Space)'" @click="toggle">
        <Icon :name="playing ? 'pause' : 'play'" />
      </button>
      <button class="round" aria-label="Close slideshow" title="Close (Esc)" @click="emit('close')"><Icon name="close" /></button>
    </div>
    <div class="progress" aria-hidden="true"><span :key="`${index}-${playing}`" :class="{ run: playing && !ended }"
      :style="{ animationDuration: `${seconds}s` }"></span></div>
  </div>
</template>

<style scoped>
.slideshow:focus { outline: none; }
.slideshow { position: fixed; inset: 0; z-index: 60; background: #000; color: #f2ede8; }
.stage { position: absolute; inset: 0; touch-action: none; cursor: pointer; }
.photo { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; user-select: none; }
.fade-enter-active, .fade-leave-active { transition: opacity 1s ease; }
.fade-enter-from, .fade-leave-to { opacity: 0; }
.bar { position: absolute; left: 0; right: 0; bottom: 0; display: flex; align-items: center; gap: 8px;
  padding: 28px 16px max(16px, env(safe-area-inset-bottom)); background: linear-gradient(transparent, rgba(0, 0, 0, 0.6)); }
.when { flex: 1; font-size: 13px; opacity: 0.85; }
.round { width: 40px; height: 40px; border-radius: 50%; border: 0; display: grid; place-items: center; color: #f2ede8;
  background: rgba(255, 255, 255, 0.12); cursor: pointer; }
.round:focus-visible { outline: 2px solid #f0956e; outline-offset: 2px; }
.progress { position: absolute; left: 0; right: 0; top: 0; height: 3px; background: rgba(255, 255, 255, 0.12); }
.progress span { display: block; height: 100%; width: 0; background: #f0956e; }
.progress span.run { animation: fill linear forwards; }
@keyframes fill { to { width: 100%; } }
@media (prefers-reduced-motion: reduce) { .fade-enter-active, .fade-leave-active { transition: none; } }
</style>
