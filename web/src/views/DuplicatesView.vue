<script setup>
// Possible duplicates: groups of near-identical photos (bursts, photos saved twice). Keepsake suggests one to keep
// (a favourite, else the biggest); tap another to keep that instead. Nothing goes without a tap, and Delete puts
// photos in Recently Deleted for 30 days (members who can't delete can hide them instead).
import { computed, onMounted, ref } from "vue";
import PhotoViewer from "@/components/viewer/PhotoViewer.vue";
import { api } from "@/lib/api.js";
import { plural } from "@/lib/format.js";
import { session, toast, toastError } from "@/lib/session.js";

const groups = ref([]);
const state = ref("loading"); // loading | working | ready
const next = ref(null);
const totals = ref({ total: 0, extra: 0 });
const loadingMore = ref(false);
const busy = ref(null); // key of the group being changed
const viewing = ref(null); // { group, index }

async function load(more = false) {
  if (more) loadingMore.value = true;
  try {
    const r = await api.duplicates(more ? next.value : undefined);
    groups.value = more ? groups.value.concat(r.groups) : r.groups;
    next.value = r.next;
    state.value = r.state;
    totals.value = { total: r.total, extra: r.extra };
  } catch (err) {
    toastError(err);
    if (!more) state.value = "ready";
  } finally {
    loadingMore.value = false;
  }
}
onMounted(() => load());

const action = computed(() => (session.admin ? "delete" : "hide"));
const others = (g) => g.items.filter((it) => it.id !== g.keep);
const removeGroup = (g) => { groups.value = groups.value.filter((x) => x.key !== g.key); };

async function tidy(g) {
  const ids = others(g).map((it) => it.id);
  busy.value = g.key;
  try {
    await (action.value === "delete" ? api.trash(ids) : api.hide(ids, true));
    removeGroup(g);
    toast(action.value === "delete" ? `Moved ${plural(ids.length, "photo")} to Recently Deleted` : `Hid ${plural(ids.length, "photo")}`,
      "info", {
        label: "Undo",
        run: async () => {
          try {
            await (action.value === "delete" ? api.untrash(ids) : api.hide(ids, false));
            groups.value = [g, ...groups.value];
          } catch (err) {
            toastError(err);
          }
        },
      });
  } catch (err) {
    toastError(err);
  } finally {
    busy.value = null;
  }
}

async function notDuplicates(g) {
  busy.value = g.key;
  try {
    await api.notDuplicates(g.items.map((it) => it.id));
    removeGroup(g);
  } catch (err) {
    toastError(err);
  } finally {
    busy.value = null;
  }
}

function onViewerClose() {
  // The viewer can hide or delete photos itself; drop groups left with one photo.
  const g = viewing.value?.group;
  viewing.value = null;
  if (g && g.items.length < 2) removeGroup(g);
  else if (g && !g.items.some((it) => it.id === g.keep)) g.keep = g.items[0].id;
}
</script>

<template>
  <main class="page">
    <RouterLink to="/albums" class="back">‹ Albums</RouterLink>
    <h1 class="section-title">Possible duplicates</h1>
    <p class="muted intro">
      Photos that look all but identical: bursts, and the same photo saved more than once. The one with a tick will be
      kept; tap another photo to keep that one instead. <b>{{ action === "delete" ? "Delete" : "Hide" }}</b>
      {{ action === "delete" ? "moves the rest to Recently Deleted for 30 days." : "takes the rest out of the library (nothing is deleted)." }}
    </p>
    <p v-if="state === 'ready' && totals.total" class="muted summary">
      {{ plural(totals.total, "group") }}, {{ totals.extra.toLocaleString() }} extra {{ totals.extra === 1 ? "copy" : "copies" }}
    </p>

    <p v-if="state === 'loading'" class="muted">Loading…</p>
    <p v-else-if="state === 'working'" class="muted empty">
      Keepsake is looking for duplicates. This takes a minute or two: come back shortly.
      <button class="btn small" @click="load()">Check again</button>
    </p>
    <p v-else-if="!groups.length" class="muted empty">No duplicates found. Nice and tidy.</p>

    <section v-for="g in groups" :key="g.key" class="group" :aria-busy="busy === g.key">
      <div class="strip">
        <button v-for="(it, i) in g.items" :key="it.id" type="button" class="thumb" :class="{ keep: it.id === g.keep }"
          :aria-pressed="it.id === g.keep" :title="it.id === g.keep ? 'Keeping this one' : 'Keep this one instead'"
          @click="g.keep = it.id" @dblclick="viewing = { group: g, index: i }">
          <img :src="it.thumb_url" alt="" loading="lazy" />
          <span v-if="it.id === g.keep" class="tick" aria-hidden="true">✓</span>
          <span v-if="it.fav" class="fav" aria-hidden="true">♥</span>
          <span v-if="it.w && it.h" class="size">{{ it.w }}×{{ it.h }}</span>
        </button>
      </div>
      <div class="row">
        <span class="muted when">{{ new Date(g.items[0].taken_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) }}</span>
        <button class="btn ghost small" @click="viewing = { group: g, index: g.items.findIndex((it) => it.id === g.keep) }">Compare</button>
        <button class="btn ghost small" :disabled="busy === g.key" @click="notDuplicates(g)">Not duplicates</button>
        <button class="btn small" :class="{ danger: action === 'delete' }" :disabled="busy === g.key" @click="tidy(g)">
          {{ action === "delete" ? "Delete" : "Hide" }} {{ plural(others(g).length, "other") }}
        </button>
      </div>
    </section>

    <div v-if="next !== null && groups.length" class="more">
      <button class="btn" :disabled="loadingMore" @click="load(true)">{{ loadingMore ? "Loading…" : "Show more" }}</button>
    </div>

    <PhotoViewer v-if="viewing" :items="viewing.group.items" :index="viewing.index" place="library"
      @close="onViewerClose" @go="(i) => (viewing.index = i)" />
  </main>
</template>

<style scoped>
.back { display: inline-block; margin-top: 16px; color: var(--muted); text-decoration: none; font-size: 14px; }
h1 { margin-top: 6px; }
.intro { max-width: 68ch; margin: 4px 0 6px; }
.summary { font-size: 13px; margin: 0 0 16px; }
.empty { padding: 32px 0; display: grid; gap: 12px; justify-items: start; }
.group { border: 1px solid var(--line); border-radius: 14px; background: var(--surface); padding: 12px; margin-bottom: 14px; }
.group[aria-busy="true"] { opacity: 0.6; }
.strip { display: flex; gap: 8px; overflow-x: auto; padding-bottom: 4px; }
.thumb { position: relative; flex: 0 0 auto; width: 150px; height: 150px; padding: 0; border: 3px solid transparent;
  border-radius: 12px; overflow: hidden; background: var(--surface-2); cursor: pointer; }
.thumb img { width: 100%; height: 100%; object-fit: cover; display: block; opacity: 0.72; transition: opacity 0.15s; }
.thumb.keep { border-color: var(--accent); }
.thumb.keep img, .thumb:hover img { opacity: 1; }
.tick { position: absolute; top: 6px; right: 6px; width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center;
  background: var(--accent); color: var(--accent-text); font-size: 14px; font-weight: 700; }
.fav { position: absolute; top: 6px; left: 8px; color: #fff; text-shadow: 0 1px 3px rgba(0, 0, 0, 0.6); }
.size { position: absolute; bottom: 4px; left: 6px; color: #fff; font-size: 11px; text-shadow: 0 1px 3px rgba(0, 0, 0, 0.7); }
.row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 10px; }
.when { margin-right: auto; font-size: 13px; }
.more { text-align: center; margin: 18px 0 30px; }
@media (max-width: 520px) { .thumb { width: 112px; height: 112px; } }
</style>
