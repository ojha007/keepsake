<script setup>
// Photo grid with optional month headings and infinite scroll (emits "more" near the bottom).
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { formatDate, formatDuration, groupByMonth } from "../lib/format.js";

const props = defineProps({
  items: { type: Array, required: true },
  byMonth: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  hasMore: { type: Boolean, default: false },
});
const emit = defineEmits(["open", "more"]);

const groups = computed(() =>
  props.byMonth ? groupByMonth(props.items) : [{ key: "all", label: "", entries: props.items.map((item, index) => ({ item, index })) }],
);

const sentinel = ref(null);
let observer;
onMounted(() => {
  observer = new IntersectionObserver((e) => {
    if (e[0].isIntersecting && props.hasMore && !props.loading) emit("more");
  }, { rootMargin: "800px" });
  if (sentinel.value) observer.observe(sentinel.value);
});
onBeforeUnmount(() => observer?.disconnect());

const label = (it) => [formatDate(it.taken_at), ...it.people].join(", ");
</script>

<template>
  <div class="grid">
    <template v-for="g in groups" :key="g.key">
      <h3 v-if="g.label" class="month">{{ g.label }}</h3>
      <button v-for="{ item, index } in g.entries" :key="item.id" class="tile" type="button"
        :aria-label="label(item)" @click="emit('open', index)">
        <img :src="item.thumb_url" alt="" loading="lazy" decoding="async" @load="$event.target.classList.add('loaded')" />
        <span v-if="item.type === 'video'" class="badge">▶ {{ formatDuration(item.duration) }}</span>
        <span v-else-if="item.type === 'live'" class="badge">LIVE</span>
        <span v-if="item.fav" class="fav" aria-label="Favourite">♥</span>
      </button>
    </template>
  </div>
  <div ref="sentinel" class="more" aria-hidden="true">{{ loading ? "Loading…" : "" }}</div>
</template>

<style scoped>
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(112px, 1fr)); gap: 3px; }
@media (min-width: 720px) { .grid { grid-template-columns: repeat(auto-fill, minmax(176px, 1fr)); gap: 4px; } }
.month { grid-column: 1 / -1; margin: 18px 2px 6px; font-family: var(--font-display); font-size: 18px; font-weight: 600; }
.month:first-child { margin-top: 2px; }
.tile { position: relative; aspect-ratio: 1; padding: 0; border: 0; overflow: hidden; border-radius: 4px; background: var(--surface-2); }
.tile img { width: 100%; height: 100%; object-fit: cover; opacity: 0; transition: opacity 0.25s, transform 0.25s; }
.tile img.loaded { opacity: 1; }
@media (hover: hover) { .tile:hover img { transform: scale(1.03); } }
.badge { position: absolute; right: 6px; bottom: 6px; color: #fff; font-size: 11px; font-weight: 700;
  background: rgba(0, 0, 0, 0.55); padding: 2px 6px; border-radius: 6px; }
.fav { position: absolute; left: 6px; bottom: 4px; color: #fff; font-size: 16px; text-shadow: 0 1px 3px rgba(0, 0, 0, 0.6); }
.more { height: 64px; display: grid; place-items: center; color: var(--muted); font-size: 13px; }
</style>
