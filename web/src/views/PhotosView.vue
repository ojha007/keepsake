<script setup>
// Photos: the library (newest first) or search results. The search lives in the URL (?q=),
// so Back works and a search can be shared within the family.
// Like Apple Photos, the library has four views: Years and Months (photo cards; tap one to go a level deeper),
// Days (the grid by day) and All Photos (the grid by month). The choice is remembered on this device.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import MemberFilter from "@/components/ui/MemberFilter.vue";
import PeriodCards from "@/components/photos/PeriodCards.vue";
import MemoriesStrip from "@/components/photos/MemoriesStrip.vue";
import PhotoGrid from "@/components/photos/PhotoGrid.vue";
import PhotoViewer from "@/components/viewer/PhotoViewer.vue";
import SearchBar from "@/components/ui/SearchBar.vue";
import TimelineRail from "@/components/photos/TimelineRail.vue";
import { api } from "@/lib/api.js";
import { plural } from "@/lib/format.js";
import { toMonthsByYear, toYears } from "@/lib/periods.js";
import { storage } from "@/lib/storage.js";
import { session, setAccountFilter, toast, toastError } from "@/lib/session.js";
import { usePagedItems } from "@/composables/usePagedItems.js";
import { useViewer } from "@/composables/useViewer.js";

const route = useRoute();
const router = useRouter();

const parsed = ref(null);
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
// the timeline (from `jumpBefore` after jumping to a year), or search results
const { items, loading, loaded, hasMore, load, more } = usePagedItems(
  (cursor) => (query.value ? api.search({ q: query.value, account: account.value })
    : api.timeline({ account: account.value, before: cursor ?? jumpBefore })),
  { onPage: (data) => { parsed.value = data.parsed || null; if (data.note) toast(data.note); } });
const viewer = useViewer(items);

async function loadMonths() {
  try {
    const d = await api.timelineMonths(account.value, true);
    months.value = d.months;
    covers.value = d.covers || {};
  } catch {
    months.value = []; // the rail and the Years / Months views are optional
  }
}

// ---- Years · Months · Days · All Photos
const VIEWS = [["years", "Years"], ["months", "Months"], ["days", "Days"], ["all", "All Photos"]];
const VIEW_KEY = "keepsake.photos.view";
const view = ref(VIEWS.some(([v]) => v === storage.get(VIEW_KEY)) ? storage.get(VIEW_KEY) : "all");
watch(view, (v) => storage.set(VIEW_KEY, v));
const covers = ref({});
const cardsView = computed(() => !query.value && ["years", "months"].includes(view.value));
const years = computed(() => toYears(months.value, covers.value));
const monthsByYear = computed(() => toMonthsByYear(months.value, covers.value));
const groupBy = computed(() => (query.value ? "none" : view.value === "days" ? "day" : "month"));
let gridView = view.value === "days" ? "days" : "all"; // where tapping a month card goes
watch(view, (v) => { if (!["years", "months"].includes(v)) gridView = v; });

async function pickYear(year) {
  view.value = "months";
  await nextTick();
  const h = document.querySelector(`[data-year="${year}"]`);
  if (h) window.scrollTo({ top: h.getBoundingClientRect().top + window.scrollY - 70 });
}
async function pickMonth(month) {
  view.value = gridView;
  await nextTick();
  jump(month);
}

watch([query, account], () => {
  jumpBefore = undefined;
  jumpedTo.value = "";
  hasNewer.value = false;
  load();
  if (!query.value) loadMonths();
}, { immediate: true });

const showRail = computed(() => !query.value && !cardsView.value && months.value.length > 2);

const nextMonth = (m) => {
  const [y, mo] = m.split("-").map(Number);
  return mo === 12 ? `${y + 1}-01` : `${y}-${String(mo + 1).padStart(2, "0")}`;
};
const scrollToMonth = (m) => {
  const h = document.querySelector(`.month[data-month="${m}"]`);
  if (!h) return false;
  // headings stick to the top, so one you've scrolled past reports where it's stuck, not where its month starts:
  // measure from the month's first photo instead
  const first = h.nextElementSibling;
  const top = first ? first.getBoundingClientRect().top - h.offsetHeight : h.getBoundingClientRect().top;
  window.scrollTo({ top: Math.max(0, top + window.scrollY - 70) });
  return true;
};

async function jump(month) {
  if (items.value.some((it) => it.taken_at.startsWith(month)) && scrollToMonth(month)) return; // already on screen
  const newest = months.value[0]?.[0];
  jumpBefore = month === newest ? undefined : nextMonth(month);
  jumpedTo.value = jumpBefore ? month : "";
  hasNewer.value = Boolean(jumpBefore);
  await load();
  await nextTick();
  scrollToMonth(items.value[0]?.taken_at.slice(0, 7));
}

function backToNewest() {
  jumpBefore = undefined;
  jumpedTo.value = "";
  hasNewer.value = false;
  load();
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

    <nav v-if="!query && months.length" class="views" aria-label="View by">
      <button v-for="[v, label] in VIEWS" :key="v" type="button" :aria-pressed="view === v" @click="view = v">{{ label }}</button>
    </nav>

    <template v-if="cardsView">
      <PeriodCards v-if="view === 'years'" :periods="years" size="year" @pick="pickYear" />
      <section v-for="y in monthsByYear" v-else :key="y.year" class="year-block">
        <h2 class="year" :data-year="y.year">{{ y.year }}</h2>
        <PeriodCards :periods="y.months" size="month" @pick="pickMonth" />
      </section>
    </template>
    <template v-else>
      <MemoriesStrip v-if="!query && !jumpedTo" />
      <div v-if="hasNewer && !query" class="newer">
        <button class="btn small" :disabled="loadingNewer" @click="loadNewer">{{ loadingNewer ? "Loading…" : "↑ Show newer photos" }}</button>
      </div>
      <PhotoGrid :items="items" :group-by="groupBy" :loading="loading" :has-more="hasMore" @open="viewer.open" @more="more" />
      <TimelineRail v-if="showRail" :months="months" :current="current" @jump="jump" />
      <button v-if="jumpedTo && !query" class="btn small primary to-newest" @click="backToNewest">↑ Back to newest</button>
    </template>

    <div v-if="loaded && !loading && !items.length && !cardsView" class="empty">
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
/* Years · Months · Days · All Photos */
.views { display: flex; justify-content: center; margin: 2px 0 16px; }
.views { width: max-content; max-width: 100%; margin-inline: auto; padding: 3px; border-radius: 999px; background: var(--surface-2); gap: 2px; }
.views button { border: 0; background: none; color: var(--muted); font: inherit; font-size: 13px; font-weight: 600; padding: 7px 14px;
  border-radius: 999px; cursor: pointer; white-space: nowrap; transition: background 0.15s, color 0.15s; }
.views button[aria-pressed="true"] { background: var(--surface); color: var(--text); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.14); }
@media (max-width: 380px) { .views button { padding: 7px 10px; font-size: 12px; } }
.year-block + .year-block { margin-top: 22px; }
.year { font-family: var(--font-display); font-size: 24px; margin: 4px 2px 10px; }
.to-newest { position: fixed; z-index: 30; right: 60px; bottom: calc(16px + var(--tabbar)); box-shadow: var(--shadow); }
.empty { text-align: center; color: var(--muted); padding: 56px 16px; max-width: 460px; margin: 0 auto; }
.empty h2 { font-family: var(--font-display); color: var(--text); margin: 0 0 6px; }
</style>
