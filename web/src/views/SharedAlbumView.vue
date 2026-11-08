<script setup>
// A shared album, opened from a link (no sign-in). Only the album's photos and dates are shown.
import { computed, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import PhotoGrid from "../components/PhotoGrid.vue";
import SimpleViewer from "../components/SimpleViewer.vue";
import { api } from "../lib/api.js";
import { downloadFiles } from "../lib/download.js";
import { plural } from "../lib/format.js";

const route = useRoute();
const items = ref([]);
const album = ref(null);
const from = ref("");
const expires = ref(null);
const next = ref(null);
const loading = ref(false);
const error = ref("");
const open = ref(-1);
const saving = ref("");

async function load(reset = true) {
  if (loading.value) return;
  loading.value = true;
  try {
    const d = await api.publicShare(route.params.token, reset ? undefined : next.value);
    album.value = d.album;
    from.value = d.from;
    expires.value = d.expires;
    items.value = reset ? d.items : [...items.value, ...d.items];
    next.value = d.next;
    document.title = `${d.album.name} · Keepsake`;
  } catch (err) {
    error.value = err.status === 404 ? err.message : "Couldn't open this album. Check your connection and try again.";
  } finally {
    loading.value = false;
  }
}
onMounted(() => load(true));

const until = computed(() => expires.value && new Date(expires.value * 1000).toLocaleDateString(undefined, { day: "numeric", month: "long" }));

const fileFor = (it) => {
  const name = `${it.taken_at.slice(0, 10)} ${it.id.slice(-6)}`;
  return it.type === "video" && it.video_url ? { name: `${name}.mp4`, url: it.video_url } : { name: `${name}.jpg`, url: it.preview_url };
};

async function downloadAll() {
  for (let guard = 0; next.value && !error.value && guard < 100; guard++) await load(false); // the whole album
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
      <PhotoGrid :items="items" :loading="loading" :has-more="Boolean(next)" :selectable="false" @open="open = $event" @more="load(false)" />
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
