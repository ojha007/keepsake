<script setup>
// "On this day": photos taken on today's date in earlier years.
import { onMounted, ref } from "vue";
import PhotoViewer from "@/components/viewer/PhotoViewer.vue";
import { api } from "@/lib/api.js";
import { cropPosition } from "@/lib/layout.js";

const groups = ref([]);
const open = ref(null); // { items, index }

onMounted(async () => {
  try {
    groups.value = (await api.memories()).groups;
  } catch {
    groups.value = []; // memories are a nice-to-have; never block the timeline
  }
});

const label = (g) => (g.years_ago === 1 ? "1 year ago" : `${g.years_ago} years ago`);
</script>

<template>
  <section v-if="groups.length" class="memories" aria-label="On this day">
    <h2>On this day</h2>
    <div class="strip">
      <button v-for="g in groups" :key="g.year" class="mem" @click="open = { items: g.items, index: 0 }">
        <span class="img" :style="{ backgroundImage: `url(${g.items[0].thumb_url})`, backgroundPosition: cropPosition(g.items[0], 0.8) }"></span>
        <span class="label"><b>{{ label(g) }}</b><span>{{ g.year }} · {{ g.count }} photo{{ g.count === 1 ? "" : "s" }}</span></span>
      </button>
    </div>
    <PhotoViewer v-if="open" :items="open.items" :index="open.index" @close="open = null"
      @go="(i) => { if (i >= 0 && i < open.items.length) open.index = i; }" />
  </section>
</template>

<style scoped>
.memories { margin: 4px 0 14px; }
h2 { font-family: var(--font-display); font-size: 18px; margin: 0 0 8px; }
.strip { display: flex; gap: 10px; overflow-x: auto; padding-bottom: 4px; scroll-snap-type: x mandatory; }
.mem { flex: 0 0 160px; height: 200px; border: 0; padding: 0; border-radius: 16px; overflow: hidden; position: relative; scroll-snap-align: start; background: var(--surface-2); }
.img { position: absolute; inset: 0; background-size: cover; background-repeat: no-repeat; }
.label { position: absolute; left: 0; right: 0; bottom: 0; padding: 26px 10px 10px; display: grid; text-align: left; color: #fff; font-size: 12px;
  background: linear-gradient(transparent, rgba(0, 0, 0, 0.65)); }
.label b { font-size: 15px; }
@media (max-width: 640px) {
  .mem { flex-basis: 116px; height: 148px; border-radius: 14px; }
  .label { padding: 20px 8px 8px; font-size: 11px; }
  .label b { font-size: 13px; }
  h2 { font-size: 16px; margin-bottom: 6px; }
}
</style>
