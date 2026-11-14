<script setup>
// One media type (Videos, Selfies, Panoramas, ...): every photo of that kind, newest first.
import { ref, watch } from "vue";
import { useRoute } from "vue-router";
import Icon from "@/components/ui/Icon.vue";
import PhotoGrid from "@/components/photos/PhotoGrid.vue";
import PhotoViewer from "@/components/viewer/PhotoViewer.vue";
import { usePagedItems } from "@/composables/usePagedItems.js";
import { useViewer } from "@/composables/useViewer.js";
import { api } from "@/lib/api.js";
import { usePageTitle } from "@/lib/pageTitle.js";

const route = useRoute();
const info = ref(null);
const { items, loading, hasMore, load, more } = usePagedItems((cursor) => api.collection(route.params.id, cursor),
  { onPage: (d) => { info.value = d.collection; } });
const viewer = useViewer(items);
usePageTitle(() => info.value?.name);
watch(() => route.params.id, (id) => id && load(), { immediate: true });
</script>

<template>
  <main class="page">
    <RouterLink to="/albums" class="back">‹ Albums</RouterLink>
    <div v-if="info" class="head">
      <Icon :name="`media-${route.params.id}`" :size="26" class="ic" />
      <h1 class="section-title">{{ info.name }}</h1>
    </div>
    <PhotoGrid :items="items" :loading="loading" :has-more="hasMore" @open="viewer.open" @more="more" />
    <p v-if="!loading && info && !items.length" class="muted empty">Nothing here yet.</p>
    <PhotoViewer v-if="viewer.index.value >= 0" :items="items" :index="viewer.index.value"
      @close="viewer.close" @go="viewer.go" />
  </main>
</template>

<style scoped>
.back { display: inline-block; margin-top: 16px; color: var(--muted); text-decoration: none; font-size: 14px; }
.head { display: flex; align-items: center; gap: 10px; margin: 6px 0 14px; }
.head h1 { margin: 0; }
.ic { color: var(--accent); }
.empty { text-align: center; padding: 40px 0; }
</style>
