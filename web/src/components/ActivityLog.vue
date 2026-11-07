<script setup>
// Live view of what the archiver is doing for one account (its run log, made readable).
// Refreshes every 5 seconds while a job is running; sticks to the bottom unless you scroll up.
import { nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { api } from "../lib/api.js";

const props = defineProps({ accountId: { type: String, required: true } });
const lines = ref(null); // null = loading
const running = ref(false);
const failed = ref(false);
const box = ref(null);
let timer = null;
let stopped = false;

const time = (t) => new Date(t * 1000).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", second: "2-digit" });

async function load() {
  try {
    const atBottom = !box.value || box.value.scrollHeight - box.value.scrollTop - box.value.clientHeight < 40;
    const r = await api.activity(props.accountId);
    lines.value = r.lines;
    running.value = r.running;
    failed.value = false;
    if (atBottom) {
      await nextTick();
      if (box.value) box.value.scrollTop = box.value.scrollHeight;
    }
  } catch {
    failed.value = true;
    if (lines.value === null) lines.value = [];
  }
  if (!stopped && (running.value || failed.value)) timer = setTimeout(load, running.value ? 5000 : 15000);
}

onMounted(load);
onBeforeUnmount(() => {
  stopped = true;
  clearTimeout(timer);
});
</script>

<template>
  <section class="activity" aria-label="Activity">
    <p class="head">
      <span v-if="running" class="live"><span class="dot"></span> Live</span>
      <span v-else class="muted">Latest run</span>
      <span v-if="failed" class="muted">· couldn't refresh, retrying</span>
    </p>
    <div ref="box" class="log" tabindex="0" aria-live="polite">
      <p v-if="lines === null" class="muted">Loading…</p>
      <p v-else-if="!lines.length" class="muted">{{ running ? "Starting up… the first lines appear within a minute." : "No activity recorded yet." }}</p>
      <p v-for="(l, i) in lines || []" :key="i" :class="l.level">
        <time>{{ time(l.t) }}</time><span>{{ l.text }}</span>
      </p>
    </div>
  </section>
</template>

<style scoped>
.activity { margin-top: 12px; border-top: 1px solid var(--line); padding-top: 10px; }
.head { display: flex; gap: 6px; align-items: center; font-size: 12px; margin: 0 0 6px; }
.live { display: inline-flex; align-items: center; gap: 6px; font-weight: 700; color: #2f8f5b; }
.dot { width: 8px; height: 8px; border-radius: 50%; background: #2f8f5b; animation: pulse 1.6s ease-in-out infinite; }
@keyframes pulse { 50% { opacity: 0.3; } }
@media (prefers-reduced-motion: reduce) { .dot { animation: none; } }
.log { max-height: 260px; overflow: auto; background: var(--surface-2); border-radius: 10px; padding: 8px 10px;
  font: 12px/1.45 ui-monospace, SFMono-Regular, Menlo, monospace; overscroll-behavior: contain; }
.log p { margin: 0; display: grid; grid-template-columns: auto 1fr; gap: 8px; overflow-wrap: anywhere; }
.log time { color: var(--muted); white-space: nowrap; }
.log .warning span { color: #9a6a12; }
.log .error span { color: var(--danger); }
</style>
