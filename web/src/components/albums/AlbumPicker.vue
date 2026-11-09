<script setup>
// "Add to album": pick an existing family album or make a new one.
import { onMounted, ref } from "vue";
import ModalDialog from "@/components/ui/ModalDialog.vue";
import { api } from "@/lib/api.js";
import { toast, toastError } from "@/lib/session.js";

const props = defineProps({ itemIds: { type: Array, required: true } });
const emit = defineEmits(["close"]);
const albums = ref(null);
const name = ref("");

onMounted(async () => {
  try {
    albums.value = (await api.albums()).albums;
  } catch (err) {
    toastError(err);
    albums.value = [];
  }
});

async function add(album) {
  try {
    const r = await api.addToAlbum(album.id, props.itemIds);
    const n = props.itemIds.length;
    if (!r.added) toast(`Already in ${album.name}`);
    else if (n === 1) toast(`Added to ${album.name}`);
    else toast(r.added === n ? `Added ${n} photos to ${album.name}` : `Added ${r.added} to ${album.name} (${n - r.added} were already there)`);
    emit("close");
  } catch (err) {
    toastError(err);
  }
}

async function create() {
  try {
    const a = await api.createAlbum(name.value.trim(), props.itemIds);
    toast(`Added to new album ${a.name}`);
    emit("close");
  } catch (err) {
    toastError(err);
  }
}
</script>

<template>
  <ModalDialog title="Add to album" @close="emit('close')">
    <form class="new" @submit.prevent="create">
      <input v-model="name" class="input" required maxlength="80" placeholder="New album, e.g. Japan 2019" aria-label="New album name" />
      <button class="btn primary" type="submit">Create</button>
    </form>
    <p v-if="albums === null" class="muted">Loading…</p>
    <ul v-else class="list">
      <li v-for="a in albums" :key="a.id">
        <button type="button" @click="add(a)">
          <span class="cover" :style="a.cover_url ? { backgroundImage: `url(${a.cover_url})` } : {}"></span>
          <span><b>{{ a.name }}</b><br /><span class="muted small">{{ a.count }} photos</span></span>
        </button>
      </li>
    </ul>
  </ModalDialog>
</template>

<style scoped>
.new { display: flex; gap: 8px; margin-bottom: 12px; }
.list { list-style: none; padding: 0; margin: 0; max-height: 50dvh; overflow-y: auto; }
.list button { display: flex; align-items: center; gap: 12px; width: 100%; text-align: left; border: 0; background: transparent; padding: 8px 4px; border-radius: 10px; color: var(--text); }
.list button:hover { background: var(--surface-2); }
.cover { width: 48px; height: 48px; border-radius: 8px; background: var(--surface-2) center / cover; flex: none; }
.small { font-size: 12px; }
</style>
