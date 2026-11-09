<script setup>
// What you can do with several selected photos. Sits at the bottom of the screen while selecting.
import { computed, ref } from "vue";
import AlbumPicker from "@/components/albums/AlbumPicker.vue";
import ModalDialog from "@/components/ui/ModalDialog.vue";
import { api } from "@/lib/api.js";
import { downloadFiles } from "@/lib/download.js";
import { eraseItems, moveItems } from "@/lib/library.js";
import { plural } from "@/lib/format.js";
import { session, toast, toastError } from "@/lib/session.js";

const props = defineProps({
  items: { type: Array, required: true }, // the selected items
  total: { type: Number, required: true },
  albumId: { type: String, default: null },
  list: { type: Array, default: null }, // the photos on screen: hiding or deleting takes them out of it
  place: { type: String, default: "library" }, // library | hidden | deleted
});
const emit = defineEmits(["clear", "select-all", "removed", "unfavourited"]);

async function move(kind) {
  if (tooMany()) return;
  busy.value = kind;
  if (await moveItems(kind, props.list || [], props.items.slice(0, MAX))) emit("clear");
  busy.value = "";
}
async function erase() {
  if (tooMany()) return;
  if (await eraseItems(props.list || [], props.items.slice(0, MAX))) emit("clear");
}

const MAX = 500;
const busy = ref("");
const picking = ref(false);
const restoring = ref(false);
const ids = computed(() => props.items.slice(0, MAX).map((it) => it.id));
const allFav = computed(() => props.items.length > 0 && props.items.every((it) => it.fav));
const archived = computed(() => props.items.filter((it) => it.archived !== false));
const none = computed(() => !props.items.length || Boolean(busy.value));

function tooMany() {
  if (props.items.length <= MAX) return false;
  toast(`Choose up to ${MAX} photos at a time`);
  return true;
}

async function favourite() {
  if (tooMany()) return;
  const fav = !allFav.value;
  busy.value = "fav";
  try {
    await api.favoriteMany(ids.value, fav);
    for (const it of props.items) it.fav = fav;
    toast(fav ? `Added ${plural(ids.value.length, "photo")} to your favourites` : "Removed from your favourites");
    if (!fav) emit("unfavourited", [...ids.value]);
  } catch (err) {
    toastError(err);
  } finally {
    busy.value = "";
  }
}

const progress = ref("");
async function download() {
  if (tooMany()) return;
  busy.value = "download";
  progress.value = "Preparing…";
  try {
    const { files } = await api.downloadLinks(ids.value);
    const stamp = new Date().toISOString().slice(0, 10);
    const n = await downloadFiles(files, `Keepsake ${stamp} (${plural(files.length, "photo")}).zip`,
      (done, total) => { progress.value = `Downloading ${done} of ${total}…`; });
    toast(n === files.length ? `Downloaded ${plural(n, "photo")}` : `Downloaded ${n} of ${files.length}; some couldn't be fetched`);
  } catch (err) {
    toastError(err);
  } finally {
    busy.value = "";
    progress.value = "";
  }
}

async function restore() {
  restoring.value = false;
  busy.value = "restore";
  try {
    const r = await api.restoreMany(archived.value.slice(0, 100).map((it) => it.id));
    toast(r.message);
  } catch (err) {
    toastError(err);
  } finally {
    busy.value = "";
  }
}

async function removeFromAlbum() {
  if (tooMany()) return;
  busy.value = "remove";
  try {
    const r = await api.removeManyFromAlbum(props.albumId, ids.value);
    toast(`Removed ${plural(r.removed, "photo")} from the album`);
    emit("removed", [...ids.value]);
  } catch (err) {
    toastError(err);
  } finally {
    busy.value = "";
  }
}
</script>

<template>
  <Teleport to="body">
    <div class="selbar" role="toolbar" aria-label="Selected photos">
      <div class="count">
        <button class="icon-btn" aria-label="Stop selecting" @click="emit('clear')">×</button>
        <span aria-live="polite"><b>{{ progress || (items.length ? `${items.length} selected` : "Select photos") }}</b></span>
        <button v-if="items.length < total && !progress" class="link" @click="emit('select-all')">Select all {{ total }}</button>
      </div>
      <div v-if="place === 'deleted'" class="actions">
        <button class="act" :disabled="none" @click="move('recover')"><span aria-hidden="true">↺</span>Recover</button>
        <button class="act danger" :disabled="none" @click="erase"><span aria-hidden="true">✕</span>Erase</button>
      </div>
      <div v-else-if="place === 'hidden'" class="actions">
        <button class="act" :disabled="none" @click="move('unhide')"><span aria-hidden="true">◉</span>Unhide</button>
        <button class="act" :disabled="none" @click="download"><span aria-hidden="true">↓</span>Download</button>
        <button v-if="session.admin" class="act danger" :disabled="none" @click="move('delete')"><span aria-hidden="true">⌫</span>Delete</button>
      </div>
      <div v-else class="actions">
        <button class="act" :disabled="none" @click="favourite">
          <span aria-hidden="true">{{ allFav ? "♥" : "♡" }}</span>{{ allFav ? "Unfavourite" : "Favourite" }}</button>
        <button class="act" :disabled="none" @click="tooMany() || (picking = true)"><span aria-hidden="true">＋</span>Album</button>
        <button class="act" :disabled="none" @click="download"><span aria-hidden="true">↓</span>Download</button>
        <button class="act" :disabled="none || !archived.length" @click="restoring = true"><span aria-hidden="true">⟲</span>Originals</button>
        <button v-if="albumId" class="act danger" :disabled="none" @click="removeFromAlbum"><span aria-hidden="true">−</span>Remove</button>
        <button v-if="list" class="act" :disabled="none" @click="move('hide')"><span aria-hidden="true">◌</span>Hide</button>
        <button v-if="list && session.admin" class="act danger" :disabled="none" @click="move('delete')"><span aria-hidden="true">⌫</span>Delete</button>
      </div>
    </div>
    <AlbumPicker v-if="picking" :item-ids="ids" @close="picking = false" />
    <ModalDialog v-if="restoring" title="Get the originals back?" @close="restoring = false">
      <p>The original files of {{ plural(Math.min(archived.length, 100), "photo") }} are in deep storage. Getting them back takes
        <b>about 12 hours</b>. Then open any of them: the originals have a <b>Download</b> link for 7 days.</p>
      <p class="muted small">Costs about US$0.02 per GB.<template v-if="archived.length > 100"> Up to 100 photos at a time.</template>
        <template v-if="archived.length < items.length"> Recent photos are still in iCloud, so they're skipped.</template></p>
      <div class="row">
        <button class="btn primary" @click="restore">Get originals</button>
        <button class="btn ghost" @click="restoring = false">Cancel</button>
      </div>
    </ModalDialog>
  </Teleport>
</template>

<style scoped>
.selbar { position: fixed; z-index: 40; /* above the phone tab bar (z 30) */ left: 50%; transform: translateX(-50%); bottom: calc(12px + var(--tabbar));
  width: min(720px, calc(100% - 16px)); background: var(--surface); border: 1px solid var(--line); border-radius: 18px;
  box-shadow: var(--shadow); padding: 8px 10px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px; }
.count { display: flex; align-items: center; gap: 6px; font-size: 14px; min-width: 0; }
.link { border: 0; background: none; color: var(--accent); font: inherit; font-size: 13px; padding: 4px; cursor: pointer; }
.actions { display: flex; gap: 2px; overflow-x: auto; scrollbar-width: none; }
.act { display: grid; justify-items: center; gap: 1px; min-width: 62px; padding: 6px 8px; border: 0; border-radius: 12px;
  background: none; color: var(--text); font: inherit; font-size: 12px; cursor: pointer; }
.act span { font-size: 18px; line-height: 1.1; }
.act:hover:not(:disabled) { background: var(--surface-2); }
.act:disabled { opacity: 0.4; cursor: default; }
.act.danger { color: var(--danger); }
@media (max-width: 520px) { .selbar { flex-direction: column; align-items: stretch; } .actions { justify-content: space-between; }
  .act { min-width: 52px; padding: 6px 4px; font-size: 11px; } }
.row { display: flex; gap: 8px; margin-top: 14px; }
.small { font-size: 13px; }
</style>
