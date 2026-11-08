<script setup>
// One album (or "Your favourites"): its photos, rename, delete.
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import PhotoGrid from "../components/PhotoGrid.vue";
import PhotoViewer from "../components/PhotoViewer.vue";
import ShareDialog from "../components/ShareDialog.vue";
import { api } from "../lib/api.js";
import { plural } from "../lib/format.js";
import { toast, toastError } from "../lib/session.js";
import { useViewer } from "../lib/viewer.js";

const route = useRoute();
const router = useRouter();
const items = ref([]);
const album = ref(null);
const next = ref(null);
const loading = ref(false);
const viewer = useViewer(items);
const isFavs = computed(() => route.params.id === "favorites");
const sharing = ref(false);

async function load(reset = true) {
  loading.value = true;
  try {
    if (isFavs.value) {
      const d = await api.favorites();
      album.value = { name: "Your favourites", count: d.items.length };
      items.value = d.items;
      next.value = null;
    } else {
      const d = await api.album(route.params.id, reset ? undefined : next.value);
      album.value = d.album;
      items.value = reset ? d.items : [...items.value, ...d.items];
      next.value = d.next;
    }
  } catch (err) {
    toastError(err);
  } finally {
    loading.value = false;
  }
}
watch(() => route.params.id, (id) => id && load(true), { immediate: true });

async function rename() {
  const name = window.prompt("Album name", album.value.name);
  if (!name || !name.trim()) return;
  try {
    await api.updateAlbum(route.params.id, { name: name.trim() });
    album.value.name = name.trim();
  } catch (err) {
    toastError(err);
  }
}

async function remove() {
  if (!window.confirm(`Delete the album "${album.value.name}"? The photos themselves are kept.`)) return;
  try {
    await api.deleteAlbum(route.params.id);
    toast("Album deleted");
    router.replace("/albums");
  } catch (err) {
    toastError(err);
  }
}

function onRemovedMany(ids) {
  const gone = new Set(ids);
  const before = items.value.length;
  items.value = items.value.filter((it) => !gone.has(it.id));
  if (album.value) album.value.count -= before - items.value.length;
}

function onRemoved(id) {
  const i = items.value.findIndex((it) => it.id === id);
  viewer.close();
  if (i >= 0) items.value.splice(i, 1);
  if (album.value) album.value.count -= 1;
}
</script>

<template>
  <main class="page">
    <RouterLink to="/albums" class="back">‹ Albums</RouterLink>
    <div v-if="album" class="head">
      <div>
        <h1 class="section-title">{{ album.name }}</h1>
        <p class="muted">{{ plural(album.count, "photo") }}{{ isFavs ? " · only you can see your favourites" : "" }}</p>
      </div>
      <div v-if="!isFavs" class="row">
        <button class="btn small primary" :disabled="!album.count" @click="sharing = true">Share</button>
        <button class="btn small" @click="rename">Rename</button>
        <button class="btn small ghost danger" @click="remove">Delete</button>
      </div>
    </div>
    <PhotoGrid :items="items" :loading="loading" :has-more="Boolean(next)" :album-id="isFavs ? null : route.params.id"
      @open="viewer.open" @more="load(false)" @removed="onRemovedMany" @unfavourited="isFavs && onRemovedMany($event)" />
    <p v-if="!loading && album && !items.length" class="muted empty">
      {{ isFavs ? "Tap ♡ Favourite on any photo to keep it here." : "Open any photo and tap Add to album to put it here." }}
    </p>
    <PhotoViewer v-if="viewer.index.value >= 0" :items="items" :index="viewer.index.value" :album-id="isFavs ? null : route.params.id"
      @close="viewer.close" @go="viewer.go" @removed="onRemoved" />
    <ShareDialog v-if="sharing" :album="{ id: route.params.id, name: album.name }" @close="sharing = false" />
  </main>
</template>

<style scoped>
.back { display: inline-block; margin-top: 16px; color: var(--muted); text-decoration: none; font-size: 14px; }
.head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: end; gap: 10px; margin-bottom: 14px; }
.head h1 { margin-top: 6px; }
.head p { margin: 0; }
.row { display: flex; gap: 8px; }
.empty { text-align: center; padding: 40px 0; }
</style>
