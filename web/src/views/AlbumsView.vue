<script setup>
// Albums: shared by the whole family. Favourites are personal and shown first.
// Below them, Media types (like Apple's Photos): Videos, Selfies, Live Photos, Panoramas, ... sorted automatically.
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import Icon from "@/components/ui/Icon.vue";
import TripCards from "@/components/albums/TripCards.vue";
import { cropPosition } from "@/lib/layout.js";
import { api } from "@/lib/api.js";
import { plural } from "@/lib/format.js";
import { session, toastError } from "@/lib/session.js";

const router = useRouter();
const albums = ref(null);
const favCount = ref(0);
const favCover = ref(null);
const name = ref("");
const collections = ref(null);
const trips = ref([]);
const places = ref(null);

onMounted(async () => {
  api.collections().then((d) => { collections.value = d.collections; }).catch(() => { collections.value = []; });
  api.trips(session.account).then((d) => { trips.value = d.trips; }).catch(() => { trips.value = []; });
  api.places().then((d) => { places.value = d; }).catch(() => { places.value = null; });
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

    <section v-if="trips.length" class="trips-block" aria-labelledby="trips-h">
      <h2 id="trips-h" class="sub"><Icon name="plane" :size="18" /> Trips</h2>
      <TripCards :trips="trips" />
    </section>

    <section v-if="collections === null || collections.length" class="types" aria-labelledby="types-h">
      <h2 id="types-h" class="sub">Media types</h2>
      <div class="type-list">
        <template v-if="collections">
          <RouterLink v-for="c in collections" :key="c.id" :to="`/collections/${c.id}`" class="type">
            <span class="tcover">
              <img v-if="c.cover_url" :src="c.cover_url" alt="" loading="lazy"
                :style="{ objectPosition: cropPosition(c, 1) }" @load="$event.target.classList.add('in')" />
            </span>
            <Icon :name="`media-${c.id}`" :size="22" class="ticon" />
            <span class="tname">{{ c.name }}</span>
            <span class="tcount muted">{{ c.count.toLocaleString() }}</span>
          </RouterLink>
        </template>
        <span v-for="n in 4" v-else :key="n" class="type ghost" aria-hidden="true"><span class="tcover"></span></span>
      </div>
    </section>

    <section class="types" aria-labelledby="util-h">
      <h2 id="util-h" class="sub">Utilities</h2>
      <div class="type-list">
        <RouterLink to="/hidden" class="type util">
          <Icon name="hide" :size="24" class="uicon" />
          <span class="tname">Hidden</span>
          <span class="tcount muted">{{ places ? places.hidden.toLocaleString() : "" }}</span>
        </RouterLink>
        <RouterLink to="/duplicates" class="type util">
          <Icon name="photos" :size="24" class="uicon" />
          <span class="tname">Possible duplicates</span>
          <span class="tcount muted"></span>
        </RouterLink>
        <RouterLink v-if="session.admin" to="/deleted" class="type util">
          <Icon name="trash" :size="24" class="uicon" />
          <span class="tname">Recently Deleted</span>
          <span class="tcount muted">{{ places ? places.deleted.toLocaleString() : "" }}</span>
        </RouterLink>
      </div>
    </section>
  </main>
</template>

<style scoped>
.trips-block { margin-top: 26px; }
.trips-block .sub { display: flex; align-items: center; gap: 6px; }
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
.types { margin-top: 34px; }
.sub { font-size: 20px; margin: 0 0 12px; }
.type-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 8px; }
.type { display: grid; grid-template-columns: 44px 22px 1fr auto; align-items: center; gap: 12px; padding: 8px 14px 8px 8px;
  border-radius: 14px; background: var(--surface); border: 1px solid var(--line); color: var(--text); text-decoration: none;
  transition: transform 0.15s, background 0.15s; }
.type:hover { background: var(--surface-2); }
.type:active { transform: scale(0.98); }
.tcover { width: 44px; height: 44px; border-radius: 10px; overflow: hidden; background: var(--surface-2); }
.tcover img { width: 100%; height: 100%; object-fit: cover; opacity: 0; transition: opacity 0.3s; }
.tcover img.in { opacity: 1; }
.ticon { color: var(--accent); }
.tname { font-weight: 600; font-size: 15px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tcount { font-size: 13px; font-variant-numeric: tabular-nums; }
.type.ghost { height: 62px; }
.type.util { grid-template-columns: 44px 1fr auto; min-height: 62px; }
.uicon { justify-self: center; color: var(--accent); }
.type.ghost .tcover { animation: shimmer 1.4s ease-in-out infinite; }
@keyframes shimmer { 50% { opacity: 0.5; } }
@media (max-width: 520px) { .type-list { grid-template-columns: 1fr; gap: 0; border-radius: 14px; overflow: hidden; border: 1px solid var(--line); }
  .type { border: 0; border-radius: 0; border-bottom: 1px solid var(--line); }
  .type:last-child { border-bottom: 0; } }
</style>
