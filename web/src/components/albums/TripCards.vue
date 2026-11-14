<script setup>
// A row of trips (Albums page): cover photo, where, when, how many photos. Scrolls sideways on a phone.
import { cropPosition } from "@/lib/layout.js";
import { daysBetween, formatSpan, plural } from "@/lib/format.js";

defineProps({ trips: { type: Array, required: true } });
const where = (t) => (t.countries.length === 1 && t.title === t.countries[0] ? t.towns.join(", ") : t.towns.slice(0, 2).join(", "));
</script>

<template>
  <div class="trips">
    <RouterLink v-for="t in trips" :key="t.id" :to="`/trips/${t.id}`" class="trip">
      <span class="cover">
        <img v-if="t.cover" :src="t.cover.thumb_url" alt="" loading="lazy" :style="{ objectPosition: cropPosition(t.cover, 0.9) }" />
      </span>
      <span class="text">
        <b>{{ t.title }}</b>
        <span v-if="where(t) && where(t) !== t.title" class="towns">{{ where(t) }}</span>
        <span class="when">{{ formatSpan(t.start, t.end) }} · {{ plural(daysBetween(t.start, t.end), "day") }} · {{ plural(t.count, "photo") }}</span>
      </span>
    </RouterLink>
  </div>
</template>

<style scoped>
.trips { display: flex; gap: 12px; overflow-x: auto; padding-bottom: 6px; scroll-snap-type: x mandatory; }
.trip { flex: 0 0 min(78vw, 300px); display: grid; text-decoration: none; color: var(--text); scroll-snap-align: start; border-radius: 16px; }
.cover { aspect-ratio: 4 / 3; border-radius: 16px; overflow: hidden; background: var(--surface-2); }
.cover img { width: 100%; height: 100%; object-fit: cover; display: block; transition: transform 0.3s ease; }
@media (hover: hover) { .trip:hover .cover img { transform: scale(1.03); } }
.text { display: grid; padding: 8px 2px 0; line-height: 1.35; }
.text b { font-size: 16px; }
.towns { font-size: 14px; }
.when { font-size: 12px; color: var(--muted); }
@media (prefers-reduced-motion: reduce) { .cover img { transition: none; } }
</style>
