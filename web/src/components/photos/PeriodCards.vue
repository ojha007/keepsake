<script setup>
// Big photo cards for the Years and Months views (like Apple Photos): a cover photo, the year or month, and how
// many photos it has. Tapping one emits "pick" with its key ("2024" or "2024-10").
import { cropPosition } from "@/lib/layout.js";
import { plural } from "@/lib/format.js";

defineProps({
  periods: { type: Array, required: true }, // [{ key, label, count, cover }]
  size: { type: String, default: "year" },  // year: one big card per row on phones; month: smaller cards
});
const emit = defineEmits(["pick"]);
</script>

<template>
  <div class="cards" :class="size">
    <button v-for="p in periods" :key="p.key" type="button" class="card" :aria-label="`${p.label}, ${plural(p.count, 'photo')}`"
      @click="emit('pick', p.key)">
      <img v-if="p.cover" :src="p.cover.thumb_url" alt="" loading="lazy" decoding="async" draggable="false"
        :style="{ objectPosition: cropPosition(p.cover, size === 'year' ? 1.6 : 1) }" @load="$event.target.classList.add('in')" />
      <span class="shade" aria-hidden="true"></span>
      <span class="text">
        <b>{{ p.label }}</b>
        <span>{{ plural(p.count, "photo") }}</span>
      </span>
    </button>
  </div>
</template>

<style scoped>
.cards { display: grid; gap: 12px; }
.cards.year { grid-template-columns: repeat(auto-fill, minmax(min(100%, 340px), 1fr)); }
.cards.month { grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 10px; }
.card { position: relative; overflow: hidden; border: 0; padding: 0; border-radius: 18px; background: var(--surface-2); cursor: pointer;
  color: #fff; text-align: left; font: inherit; transition: transform 0.18s ease; }
.year .card { aspect-ratio: 16 / 10; }
.month .card { aspect-ratio: 1; border-radius: 14px; }
.card:hover { transform: scale(1.01); }
.card:active { transform: scale(0.98); }
.card:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
.card img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; opacity: 0; transition: opacity 0.3s ease; }
.card img.in { opacity: 1; }
.shade { position: absolute; inset: 0; background: linear-gradient(transparent 45%, rgba(0, 0, 0, 0.55)); }
.text { position: absolute; left: 14px; right: 14px; bottom: 12px; display: grid; gap: 1px; text-shadow: 0 1px 6px rgba(0, 0, 0, 0.45); }
.text b { font-family: var(--font-display); font-size: 30px; line-height: 1.05; }
.month .text { left: 10px; bottom: 9px; }
.month .text b { font-size: 18px; }
.text span { font-size: 13px; opacity: 0.9; }
.month .text span { font-size: 12px; }
@media (prefers-reduced-motion: reduce) { .card, .card img { transition: none; } }
</style>
