<script setup>
// Albums: shared by the whole family. Favourites are personal and shown first.
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { api } from "../lib/api.js";
import { plural } from "../lib/format.js";
import { toastError } from "../lib/session.js";

const router = useRouter();
const albums = ref(null);
const favCount = ref(0);
const favCover = ref(null);
const name = ref("");

onMounted(async () => {
  try {
    const [a, f] = await Promise.all([api.albums(), api.favorites()]);
    albums.value = a.albums;
    favCount.value = f.items.length;
    favCover.value = f.items[0]?.thumb_url || null;
  } catch (err) {
    toastError(err);
    albums.value = [];
  }
});

async function create() {
  try {
    const a = await api.createAlbum(name.value.trim());
    router.push({ name: "album", params: { id: a.id } });
  } catch (err) {
    toastError(err);
  }
}
</script>

<template>
  <main class="page">
    <div class="head">
      <h1 class="section-title">Albums</h1>
      <form class="new" @submit.prevent="create">
        <input v-model="name" class="input" required maxlength="80" placeholder="New album name" aria-label="New album name" />
        <button class="btn primary" type="submit">Create</button>
      </form>
    </div>
    <p class="muted intro">Albums are shared with the whole family. Add photos from any photo's <b>Add to album</b> button.</p>

    <div class="albums">
      <RouterLink to="/albums/favorites" class="album">
        <span class="cover fav" :style="favCover ? { backgroundImage: `url(${favCover})` } : {}"><span>♥</span></span>
        <b>Your favourites</b>
        <span class="muted small">{{ plural(favCount, "photo") }} · only you</span>
      </RouterLink>
      <RouterLink v-for="a in albums || []" :key="a.id" :to="`/albums/${a.id}`" class="album">
        <span class="cover" :style="a.cover_url ? { backgroundImage: `url(${a.cover_url})` } : {}"></span>
        <b>{{ a.name }}</b>
        <span class="muted small">{{ plural(a.count, "photo") }}</span>
      </RouterLink>
    </div>
    <p v-if="albums && !albums.length" class="muted empty">No family albums yet. Create one above, or from any photo.</p>
  </main>
</template>

<style scoped>
.head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: end; gap: 12px; }
.new { display: flex; gap: 8px; flex: 0 1 380px; }
.intro { margin: 6px 0 18px; }
.albums { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 18px 14px; }
.album { display: grid; gap: 2px; text-decoration: none; color: var(--text); }
.cover { aspect-ratio: 1; border-radius: 14px; background: var(--surface-2) center / cover; margin-bottom: 6px; position: relative; }
.cover.fav span { position: absolute; right: 10px; bottom: 6px; color: #fff; font-size: 22px; text-shadow: 0 1px 4px rgba(0, 0, 0, 0.5); }
.cover.fav:not([style*="url"]) { background: color-mix(in srgb, var(--accent) 22%, var(--surface-2)); }
.small { font-size: 12px; }
.empty { margin-top: 24px; }
</style>
