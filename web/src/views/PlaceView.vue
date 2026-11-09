<script setup>
// Hidden and Recently Deleted: photos taken out of the library, kept here until they're put back
// (or, for Recently Deleted, erased for good after 30 days).
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import PhotoGrid from "@/components/photos/PhotoGrid.vue";
import PhotoViewer from "@/components/viewer/PhotoViewer.vue";
import { usePagedItems } from "@/composables/usePagedItems.js";
import { useViewer } from "@/composables/useViewer.js";
import { api } from "@/lib/api.js";
import { plural } from "@/lib/format.js";
import { eraseItems } from "@/lib/library.js";

const route = useRoute();
const place = computed(() => route.meta.place); // "hidden" | "deleted"
const days = ref(30);
const { items, loading, hasMore, load, more } = usePagedItems(
  (cursor) => (place.value === "hidden" ? api.hidden : api.deleted)(cursor), { onPage: (d) => { days.value = d.days || 30; } });
const viewer = useViewer(items);
watch(place, () => load(), { immediate: true });
const soonest = computed(() => Math.min(...items.value.map((it) => it.days_left ?? days.value)));
</script>

<template>
  <main class="page">
    <RouterLink to="/albums" class="back">‹ Albums</RouterLink>
    <div class="head">
      <div>
        <h1 class="section-title">{{ place === "hidden" ? "Hidden" : "Recently Deleted" }}</h1>
        <p v-if="place === 'hidden'" class="muted">Hidden from the timeline, search, albums, the map and memories, for the
          whole family. Nothing is deleted: tap <b>Unhide</b> to put a photo back.</p>
        <p v-else class="muted">Photos stay here for {{ days }} days, then are erased from the archive for good.
          <template v-if="items.length && soonest < days"> The first will go in {{ plural(soonest, "day") }}.</template>
          Tap <b>Recover</b> to put one back.</p>
      </div>
      <button v-if="place === 'deleted' && items.length" class="btn small ghost danger" @click="eraseItems(items, null)">Erase all now</button>
    </div>
    <PhotoGrid :items="items" :loading="loading" :has-more="hasMore" :place="place" @open="viewer.open" @more="more" />
    <p v-if="!loading && !items.length" class="muted empty">
      {{ place === "hidden" ? "No hidden photos. Open any photo and tap Hide to tuck it away here." : "Nothing deleted recently." }}
    </p>
    <PhotoViewer v-if="viewer.index.value >= 0" :items="items" :index="viewer.index.value" :place="place"
      @close="viewer.close" @go="viewer.go" />
  </main>
</template>

<style scoped>
.back { display: inline-block; margin-top: 16px; color: var(--muted); text-decoration: none; font-size: 14px; }
.head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: end; gap: 10px; margin-bottom: 14px; }
.head h1 { margin-top: 6px; }
.head p { margin: 4px 0 0; max-width: 60ch; }
.empty { text-align: center; padding: 40px 0; }
</style>
