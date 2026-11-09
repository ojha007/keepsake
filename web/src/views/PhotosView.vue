<script setup>
// Photos: timeline (newest first, by month) or search results. The search lives in the URL (?q=),
// so Back works and a search can be shared within the family.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import MemberFilter from "../components/MemberFilter.vue";
import MemoriesStrip from "../components/MemoriesStrip.vue";
import PhotoGrid from "../components/PhotoGrid.vue";
import PhotoViewer from "../components/PhotoViewer.vue";
import SearchBar from "../components/SearchBar.vue";
import TimelineRail from "../components/TimelineRail.vue";
import { api } from "../lib/api.js";
import { plural } from "../lib/format.js";
import { session, setAccountFilter, toast, toastError } from "../lib/session.js";
import { useViewer } from "../lib/viewer.js";

const route = useRoute();
const router = useRouter();

const items = ref([]);
const next = ref(null);
const loading = ref(false);
const parsed = ref(null);
const loaded = ref(false);
let requestId = 0;
// year rail + jumping around the timeline
const months = ref([]); // [["2024-04", 312], ...] newest first
const current = ref(""); // month at the top of the screen
const jumpedTo = ref(""); // set while viewing from an older point (newer photos load on demand)
const hasNewer = ref(false);
const loadingNewer = ref(false);
let jumpBefore;

const query = computed(() => (route.query.q || "").toString());
const account = computed({ get: () => session.account, set: (id) => { setAccountFilter(id); } });
const attention = computed(() => session.accounts.filter((a) => ["needs_reconnect", "failed"].includes(a.status)));
const WEEK = 7 * 86400;
const expiring = computed(() => session.accounts.filter((a) => a.status === "linked" && a.session_expires
  && a.session_expires - Date.now() / 1000 < WEEK));
const daysLeft = (a) => Math.max(0, Math.round((a.session_expires - Date.now() / 1000) / 86400));
const viewer = useViewer(items);

async function load(reset) {
  if (loading.value && !reset) return;
  const id = ++requestId;
  loading.value = true;
  try {
    const data = query.value
      ? await api.search({ q: query.value, account: account.value })
      : await api.timeline({ account: account.value, before: reset ? jumpBefore : next.value });
    if (id !== requestId) return;
    items.value = reset ? data.items : [...items.value, ...data.items];
    next.value = data.next || null;
    parsed.value = data.parsed || null;
    if (data.note) toast(data.note);
  } catch (err) {
    toastError(err);
  } finally {
    if (id === requestId) {
      loading.value = false;
      loaded.value = true;
    }
  }
}

async function loadMonths() {
  try {
    months.value = (await api.timelineMonths(account.value)).months;
  } catch {
    months.value = []; // the rail is optional
  }
}

watch([query, account], () => {
  jumpBefore = undefined;
  jumpedTo.value = "";
  hasNewer.value = false;
  load(true);
  if (!query.value) loadMonths();
}, { immediate: true });

const showRail = computed(() => !query.value && months.value.length > 2);

const nextMonth = (m) => {
  const [y, mo] = m.split("-").map(Number);
  return mo === 12 ? `${y + 1}-01` : `${y}-${String(mo + 1).padStart(2, "0")}`;
};
const scrollToMonth = (m) => {
  const h = document.querySelector(`.month[data-month="${m}"]`);
  if (h) window.scrollTo({ top: h.getBoundingClientRect().top + window.scrollY - 70 });
  return Boolean(h);
};

async function jump(month) {
  if (items.value.some((it) => it.taken_at.startsWith(month)) && scrollToMonth(month)) return; // already on screen
  const newest = months.value[0]?.[0];
  jumpBefore = month === newest ? undefined : nextMonth(month);
  jumpedTo.value = jumpBefore ? month : "";
  hasNewer.value = Boolean(jumpBefore);
  await load(true);
  await nextTick();
  scrollToMonth(items.value[0]?.taken_at.slice(0, 7));
}

function backToNewest() {
  jumpBefore = undefined;
  jumpedTo.value = "";
  hasNewer.value = false;
  load(true);
  window.scrollTo({ top: 0 });
}

async function loadNewer() {
  if (loadingNewer.value || !items.value.length) return;
  loadingNewer.value = true;
  const first = items.value[0];
  try {
    const data = await api.timeline({ account: account.value, after: `${first.taken_at}#${first.id}` });
    const before = document.documentElement.scrollHeight;
    items.value = [...data.items, ...items.value];
    hasNewer.value = data.newer;
    if (!data.newer) jumpedTo.value = "";
    await nextTick();
    window.scrollBy(0, document.documentElement.scrollHeight - before); // keep what you were looking at in place
  } catch (err) {
    toastError(err);
  } finally {
    loadingNewer.value = false;
  }
}

// which month is at the top of the screen (for the rail's marker)
let raf = 0;
function onScroll() {
  cancelAnimationFrame(raf);
  raf = requestAnimationFrame(() => {
    let m = "";
    for (const h of document.querySelectorAll(".month[data-month]")) {
      if (h.getBoundingClientRect().top < 140) m = h.dataset.month;
      else break;
    }
    current.value = m || items.value[0]?.taken_at.slice(0, 7) || "";
  });
}
onMounted(() => window.addEventListener("scroll", onScroll, { passive: true }));
onBeforeUnmount(() => {
  window.removeEventListener("scroll", onScroll);
  cancelAnimationFrame(raf);
});
watch(items, () => onScroll());

function search(text) {
  const { photo, ...rest } = route.query; // eslint-disable-line no-unused-vars
  router.push({ query: { ...rest, q: text || undefined } });
}

const summary = computed(() => {
  const p = parsed.value;
  if (!query.value || !p) return "";
  const parts = [];
  if (p.people.length) parts.push(p.people.join(" + "));
  if (p.text) parts.push(`“${p.text}”`);
  if (p.year) parts.push(String(p.year));
  if (p.videos_only) parts.push("videos");
  if (p.collection) parts.push(p.collection.toLowerCase());
  return [plural(items.value.length, "result"), ...parts].join(" · ");
});
</script>

<template>
  <main class="page" :class="{ 'with-rail': showRail }">
    <div v-for="a in attention" :key="a.id" class="banner" role="status">
      <span><b>{{ a.name }}'s iCloud</b> needs reconnecting, so new photos aren't being archived.</span>
      <RouterLink v-if="session.admin" to="/settings" class="btn small">Fix it</RouterLink>
      <span v-else class="muted">Ask a family admin to reconnect it.</span>
    </div>
    <div v-for="a in expiring" :key="'x' + a.id" class="banner soon" role="status">
      <span v-if="daysLeft(a) > 0"><b>{{ a.name }}'s iCloud</b> sign-in runs out in {{ daysLeft(a) }} day{{ daysLeft(a) === 1 ? "" : "s" }}. Reconnect to keep archiving.</span>
      <span v-else><b>{{ a.name }}'s iCloud</b> sign-in has run out. Reconnect to keep archiving.</span>
      <RouterLink v-if="session.admin" to="/settings" class="btn small">Reconnect</RouterLink>
      <span v-else class="muted">Ask a family admin to reconnect it.</span>
    </div>
    <SearchBar :model-value="query" @search="search" />
    <div class="filters">
      <MemberFilter v-model="account" :accounts="session.accounts" />
      <p v-if="summary" class="summary">{{ summary }}</p>
    </div>

    <MemoriesStrip v-if="!query && !jumpedTo" />
    <div v-if="hasNewer && !query" class="newer">
      <button class="btn small" :disabled="loadingNewer" @click="loadNewer">{{ loadingNewer ? "Loading…" : "↑ Show newer photos" }}</button>
    </div>
    <PhotoGrid :items="items" :by-month="!query" :loading="loading" :has-more="Boolean(next)" @open="viewer.open" @more="load(false)" />
    <TimelineRail v-if="showRail" :months="months" :current="current" @jump="jump" />
    <button v-if="jumpedTo && !query" class="btn small primary to-newest" @click="backToNewest">↑ Back to newest</button>

    <div v-if="loaded && !loading && !items.length" class="empty">
      <template v-if="query">
        <h2>No matches</h2>
        <p>Try fewer words, or name people on the <RouterLink to="/people">People</RouterLink> page so searches like “Mum at the beach” work.</p>
      </template>
      <template v-else>
        <h2>No photos yet</h2>
        <p v-if="!session.accounts.length && session.admin">Connect an iCloud account in <RouterLink to="/settings">Settings</RouterLink> to get started.</p>
        <p v-else>Photos appear here as the first archive run makes previews. A big library can take a few hours.</p>
      </template>
    </div>

    <PhotoViewer v-if="viewer.index.value >= 0" :items="items" :index="viewer.index.value" @close="viewer.close" @go="viewer.go" />
  </main>
</template>

<style scoped>
.filters { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-bottom: 14px; }
.summary { color: var(--muted); font-size: 13px; margin: 0; }
.banner { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin-top: 14px;
  padding: 10px 14px; border-radius: 12px; background: color-mix(in srgb, var(--danger) 10%, var(--surface)); border: 1px solid color-mix(in srgb, var(--danger) 30%, transparent); font-size: 14px; }
.banner.soon { background: color-mix(in srgb, #c98a1b 12%, var(--surface)); border-color: color-mix(in srgb, #c98a1b 35%, transparent); }
@media (hover: hover) { .with-rail { padding-right: 56px; } }
.newer { display: flex; justify-content: center; margin: 4px 0 10px; }
.to-newest { position: fixed; z-index: 30; right: 60px; bottom: calc(16px + var(--tabbar)); box-shadow: var(--shadow); }
.empty { text-align: center; color: var(--muted); padding: 56px 16px; max-width: 460px; margin: 0 auto; }
.empty h2 { font-family: var(--font-display); color: var(--text); margin: 0 0 6px; }
</style>
