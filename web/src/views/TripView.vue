<script setup>
// One trip: every photo from its first to its last day away, oldest first, by day. Play it as a slideshow.
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import PhotoGrid from "@/components/photos/PhotoGrid.vue";
import PhotoViewer from "@/components/viewer/PhotoViewer.vue";
import Slideshow from "@/components/viewer/Slideshow.vue";
import { api } from "@/lib/api.js";
import { daysBetween, formatSpan, plural } from "@/lib/format.js";
import { usePageTitle } from "@/lib/pageTitle.js";
import { usePagedItems } from "@/composables/usePagedItems.js";
import { useViewer } from "@/composables/useViewer.js";

const route = useRoute();
const trip = ref(null);
const showing = ref(false);
const { items, loading, loaded, hasMore, load, more } = usePagedItems(() => api.trip(route.params.id),
  { onPage: (d) => { trip.value = d.trip; } });
const viewer = useViewer(items);
usePageTitle(() => trip.value?.title);
watch(() => route.params.id, (id) => id && load(), { immediate: true });

const towns = computed(() => (trip.value?.towns || []).join(" · "));
</script>

<template>
  <main class="page">
    <RouterLink to="/albums" class="back">‹ Albums</RouterLink>
    <div v-if="loaded && !trip" class="missing">
      <h1 class="section-title">Trip not found</h1>
      <p class="muted">Trips are worked out again each day, so this one may have changed. <RouterLink to="/albums">See all trips</RouterLink></p>
    </div>
    <div v-if="trip" class="head">
      <div>
        <h1 class="section-title">{{ trip.title }}</h1>
        <p v-if="towns && towns !== trip.title" class="towns">{{ towns }}</p>
        <p class="muted">{{ formatSpan(trip.start, trip.end) }} · {{ plural(daysBetween(trip.start, trip.end), "day") }} ·
          {{ plural(items.length, "photo") }}</p>
      </div>
      <button class="btn small" :disabled="items.length < 2" @click="showing = true">▶ Slideshow</button>
    </div>
    <PhotoGrid :items="items" group-by="day" :loading="loading" :has-more="hasMore" @open="viewer.open" @more="more" />
    <PhotoViewer v-if="viewer.index.value >= 0" :items="items" :index="viewer.index.value" @close="viewer.close" @go="viewer.go" />
    <Slideshow v-if="showing" :items="items" @close="showing = false" />
  </main>
</template>

<style scoped>
.back { display: inline-block; margin-top: 16px; color: var(--muted); text-decoration: none; font-size: 14px; }
.head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: end; gap: 10px; margin-bottom: 14px; }
.head h1 { margin: 6px 0 2px; }
.head p { margin: 0; }
.towns { font-size: 15px; }
.missing { padding: 24px 0; }
</style>
