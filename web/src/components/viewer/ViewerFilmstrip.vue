<script setup>
// The row of nearby photos at the bottom of the viewer; the current one stays centred.
import { computed, nextTick, ref, watch } from "vue";
import { formatLongDate } from "@/lib/format.js";

const props = defineProps({
  items: { type: Array, required: true },
  index: { type: Number, required: true },
});
const emit = defineEmits(["go"]);
const AROUND = 20;

const strip = ref(null);
const shown = computed(() => {
  const from = Math.max(0, props.index - AROUND);
  return props.items.slice(from, props.index + AROUND + 1).map((it, k) => ({ it, i: from + k }));
});
watch(() => props.index, async () => {
  await nextTick();
  strip.value?.querySelector(".frame.current")?.scrollIntoView({ block: "nearest", inline: "center", behavior: "smooth" });
}, { immediate: true });
</script>

<template>
  <nav ref="strip" class="bar strip" aria-label="Nearby photos">
    <button v-for="{ it, i } in shown" :key="it.id" class="frame" :class="{ current: i === index }"
      :aria-label="formatLongDate(it.taken_at)" :aria-current="i === index" @click="emit('go', i)">
      <img :src="it.thumb_url" alt="" loading="lazy" draggable="false" />
    </button>
  </nav>
</template>

<style scoped>
.strip { position: absolute; left: 0; right: 0; bottom: 0; display: flex; gap: 4px; padding: 28px 12px max(12px, env(safe-area-inset-bottom));
  overflow-x: auto; scrollbar-width: none; background: linear-gradient(transparent, rgba(0, 0, 0, 0.6)); justify-content: safe center; }
.strip::-webkit-scrollbar { display: none; }
.frame { flex: none; width: 44px; height: 56px; padding: 0; border: 0; border-radius: 8px; overflow: hidden; cursor: pointer; opacity: 0.55;
  background: #222; transition: opacity 0.15s, transform 0.15s, width 0.2s; }
.frame img { width: 100%; height: 100%; object-fit: cover; }
.frame:hover { opacity: 0.9; }
.frame.current { opacity: 1; width: 64px; box-shadow: 0 0 0 2px #f2ede8; }
.frame:focus-visible { outline: 2px solid #f0956e; outline-offset: 2px; }
</style>
