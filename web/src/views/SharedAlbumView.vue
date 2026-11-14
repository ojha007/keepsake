<script setup>
// A shared album, opened from a link (no sign-in). Only the album's photos and dates are shown.
import { computed, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import PhotoGrid from "@/components/photos/PhotoGrid.vue";
import SimpleViewer from "@/components/photos/SimpleViewer.vue";
import { usePagedItems } from "@/composables/usePagedItems.js";
import { api } from "@/lib/api.js";
import { downloadFiles } from "@/lib/download.js";
import { plural } from "@/lib/format.js";
import { usePageTitle } from "@/lib/pageTitle.js";

const route = useRoute();
const album = ref(null);
usePageTitle(() => album.value?.name);
const from = ref("");
const expires = ref(null);
const error = ref("");
const open = ref(-1);
const saving = ref("");

const { items, next, loading, hasMore, load, more } = usePagedItems((cursor) => api.publicShare(route.params.token, cursor), {
  onPage: (d) => {
    album.value = d.album;
    from.value = d.from;
    expires.value = d.expires;
    document.title = `${d.album.name} · Keepsake`;
  },
  onError: (err) => {
    error.value = err.status === 404 ? err.message : "Couldn't open this album. Check your connection and try again.";
  },
});
onMounted(() => load());

const until = computed(() => expires.value && new Date(expires.value * 1000).toLocaleDateString(undefined, { day: "numeric", month: "long" }));

const fileFor = (it) => {
  const name = `${it.taken_at.slice(0, 10)} ${it.id.slice(-6)}`;
  return it.type === "video" && it.video_url ? { name: `${name}.mp4`, url: it.video_url } : { name: `${name}.jpg`, url: it.preview_url };
};

async function downloadAll() {
  for (let guard = 0; next.value && !error.value && guard < 100; guard++) await more(); // the whole album
  saving.value = "Preparing…";
  try {
    await downloadFiles(items.value.map(fileFor), `${album.value.name}.zip`, (d, t) => { saving.value = `Downloading ${d} of ${t}…`; });
  } catch (err) {
    window.alert(err.message);
  } finally {
    saving.value = "";
  }
}
</script>

<template>
  <main class="shared">
    <header class="top">
      <span class="brand"><img src="/icon.svg" alt="" width="28" height="28" /> Keepsake</span>
    </header>
    <div v-if="error" class="empty">
      <h1>Link not available</h1>
      <p>{{ error }}</p>
      <p class="muted">Ask whoever sent it for a new link.</p>
    </div>
    <template v-else-if="album">
      <div class="head">
        <div>
          <h1>{{ album.name }}</h1>
          <p class="muted">{{ plural(album.count, "photo") }}<template v-if="from"> · shared by {{ from }}</template>
            <template v-if="until"> · link works until {{ until }}</template></p>
        </div>
        <button class="btn small" :disabled="Boolean(saving) || !items.length" @click="downloadAll">{{ saving || "Download all" }}</button>
      </div>
      <PhotoGrid :items="items" :loading="loading" :has-more="hasMore" :selectable="false" @open="open = $event" @more="more" />
    </template>
    <p v-else class="muted empty">Opening album…</p>
    <SimpleViewer v-if="open >= 0" :items="items" :index="open" :file-for="fileFor" @close="open = -1" @go="open = $event" />
  </main>
</template>

<style scoped>
.shared { max-width: 1200px; margin: 0 auto; padding: 0 16px 40px; }
.top { display: flex; align-items: center; height: 56px; }
.brand { display: inline-flex; align-items: center; gap: 8px; font-family: var(--font-display); font-weight: 700; font-size: 18px; }
.head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: end; gap: 10px; margin: 8px 0 16px; }
h1 { font-family: var(--font-display); font-size: 28px; margin: 0 0 4px; }
.head p { margin: 0; }
.empty { text-align: center; padding: 72px 16px; max-width: 460px; margin: 0 auto; }
</style>
