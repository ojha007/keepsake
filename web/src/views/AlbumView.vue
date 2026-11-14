<script setup>
// One album (or "Your favourites"): its photos, rename, delete.
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import PhotoGrid from "@/components/photos/PhotoGrid.vue";
import PhotoViewer from "@/components/viewer/PhotoViewer.vue";
import Slideshow from "@/components/viewer/Slideshow.vue";
import ShareDialog from "@/components/albums/ShareDialog.vue";
import { api } from "@/lib/api.js";
import { plural } from "@/lib/format.js";
import { toast, toastError } from "@/lib/session.js";
import { usePagedItems } from "@/composables/usePagedItems.js";
import { useViewer } from "@/composables/useViewer.js";
import { usePageTitle } from "@/lib/pageTitle.js";

const route = useRoute();
const router = useRouter();
const album = ref(null);
const isFavs = computed(() => route.params.id === "favorites");
const sharing = ref(false);
const showing = ref(false); // the slideshow
const { items, loading, loaded, hasMore, load, more } = usePagedItems(
  (cursor) => (isFavs.value ? api.favorites() : api.album(route.params.id, cursor)),
  { onPage: (d) => { album.value = d.album || { name: "Your favourites", count: d.items.length }; } });
const viewer = useViewer(items);
usePageTitle(() => album.value?.name);
watch(() => route.params.id, (id) => id && load(), { immediate: true });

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
    <div v-if="loaded && !album" class="missing">
      <h1 class="section-title">Album not found</h1>
      <p class="muted">It may have been deleted. <RouterLink to="/albums">See all albums</RouterLink></p>
    </div>
    <div v-if="album" class="head">
      <div>
        <h1 class="section-title">{{ album.name }}</h1>
        <p class="muted">{{ plural(album.count, "photo") }}{{ isFavs ? " · only you can see your favourites" : "" }}</p>
      </div>
      <div class="row">
        <button class="btn small" :disabled="items.length < 2" @click="showing = true">▶ Slideshow</button>
        <template v-if="!isFavs">
        <button class="btn small primary" :disabled="!album.count" @click="sharing = true">Share</button>
        <button class="btn small" @click="rename">Rename</button>
        <button class="btn small ghost danger" @click="remove">Delete</button>
        </template>
      </div>
    </div>
    <PhotoGrid :items="items" :loading="loading" :has-more="hasMore" :album-id="isFavs ? null : route.params.id"
      @open="viewer.open" @more="more" @removed="onRemovedMany" @unfavourited="isFavs && onRemovedMany($event)" />
    <p v-if="!loading && album && !items.length" class="muted empty">
      {{ isFavs ? "Tap ♡ Favourite on any photo to keep it here." : "Open any photo and tap Add to album to put it here." }}
    </p>
    <PhotoViewer v-if="viewer.index.value >= 0" :items="items" :index="viewer.index.value" :album-id="isFavs ? null : route.params.id"
      @close="viewer.close" @go="viewer.go" @removed="onRemoved" />
    <Slideshow v-if="showing" :items="items" @close="showing = false" />
    <ShareDialog v-if="sharing" :album="{ id: route.params.id, name: album.name }" @close="sharing = false" />
  </main>
</template>

<style scoped>
.missing { padding: 24px 0; }
.back { display: inline-block; margin-top: 16px; color: var(--muted); text-decoration: none; font-size: 14px; }
.head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: end; gap: 10px; margin-bottom: 14px; }
.head h1 { margin-top: 6px; }
.head p { margin: 0; }
.row { display: flex; gap: 8px; }
.empty { text-align: center; padding: 40px 0; }
</style>
