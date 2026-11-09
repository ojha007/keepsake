<script setup>
// One media type (Videos, Selfies, Panoramas, ...): every photo of that kind, newest first.
import { ref, watch } from "vue";
import { useRoute } from "vue-router";
import CollectionIcon from "../components/CollectionIcon.vue";
import PhotoGrid from "../components/PhotoGrid.vue";
import PhotoViewer from "../components/PhotoViewer.vue";
import { api } from "../lib/api.js";
import { toastError } from "../lib/session.js";
import { useViewer } from "../lib/viewer.js";

const route = useRoute();
const items = ref([]);
const info = ref(null);
const next = ref(null);
const loading = ref(false);
const viewer = useViewer(items);

async function load(reset = true) {
  loading.value = true;
  try {
    const d = await api.collection(route.params.id, reset ? undefined : next.value);
    info.value = d.collection;
    items.value = reset ? d.items : [...items.value, ...d.items];
    next.value = d.next;
  } catch (err) {
    toastError(err);
  } finally {
    loading.value = false;
  }
}
watch(() => route.params.id, (id) => id && load(true), { immediate: true });
</script>

<template>
  <main class="page">
    <RouterLink to="/albums" class="back">‹ Albums</RouterLink>
    <div v-if="info" class="head">
      <CollectionIcon :id="route.params.id" class="ic" />
      <h1 class="section-title">{{ info.name }}</h1>
    </div>
    <PhotoGrid :items="items" :loading="loading" :has-more="Boolean(next)" @open="viewer.open" @more="load(false)" />
    <p v-if="!loading && info && !items.length" class="muted empty">Nothing here yet.</p>
    <PhotoViewer v-if="viewer.index.value >= 0" :items="items" :index="viewer.index.value"
      @close="viewer.close" @go="viewer.go" />
  </main>
</template>

<style scoped>
.back { display: inline-block; margin-top: 16px; color: var(--muted); text-decoration: none; font-size: 14px; }
.head { display: flex; align-items: center; gap: 10px; margin: 6px 0 14px; }
.head h1 { margin: 0; }
.ic { width: 26px; height: 26px; color: var(--accent); }
.empty { text-align: center; padding: 40px 0; }
</style>
