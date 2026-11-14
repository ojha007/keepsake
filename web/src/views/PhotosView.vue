<script setup>
// Photos: the library (newest first) or search results. The search lives in the URL (?q=), so Back works and a
// search can be shared within the family. The pieces: usePhotoViews (Years · Months · Days · All Photos),
// useTimelineJump (the year rail and month cards), useMonthAtTop, AccountAlerts.
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import AccountAlerts from "@/components/photos/AccountAlerts.vue";
import MemberFilter from "@/components/ui/MemberFilter.vue";
import PeriodCards from "@/components/photos/PeriodCards.vue";
import MemoriesStrip from "@/components/photos/MemoriesStrip.vue";
import PhotoGrid from "@/components/photos/PhotoGrid.vue";
import PhotoViewer from "@/components/viewer/PhotoViewer.vue";
import SearchBar from "@/components/ui/SearchBar.vue";
import TimelineRail from "@/components/photos/TimelineRail.vue";
import { api } from "@/lib/api.js";
import { searchSummary } from "@/lib/searchSummary.js";
import { session, setAccountFilter, toast } from "@/lib/session.js";
import { useMediaQuery } from "@/composables/useMediaQuery.js";
import { useMonthAtTop } from "@/composables/useMonthAtTop.js";
import { usePagedItems } from "@/composables/usePagedItems.js";
import { VIEWS, usePhotoViews } from "@/composables/usePhotoViews.js";
import { useTimelineJump } from "@/composables/useTimelineJump.js";
import { useViewer } from "@/composables/useViewer.js";
import { usePageTitle } from "@/lib/pageTitle.js";

const route = useRoute();
const router = useRouter();
const query = computed(() => (route.query.q || "").toString());
const searching = computed(() => Boolean(query.value));
usePageTitle(() => query.value ? `“${query.value}”` : "Photos");
const account = computed({ get: () => session.account, set: (id) => { setAccountFilter(id); } });

// the library's shape: photos per month (the year rail) and each month's cover (Years and Months)
const months = ref([]); // [["2024-04", 312], ...] newest first
const covers = ref({});
async function loadMonths() {
  try {
    const d = await api.timelineMonths(account.value, true);
    months.value = d.months;
    covers.value = d.covers || {};
  } catch {
    months.value = []; // the rail and the Years / Months views are optional
  }
}

// the timeline (from where you jumped to), or search results
const parsed = ref(null);
const { items, loading, loaded, hasMore, load, more } = usePagedItems(
  (cursor) => (searching.value ? api.search({ q: query.value, account: account.value })
    : api.timeline({ account: account.value, before: cursor ?? jumps.before() })),
  { onPage: (data) => { parsed.value = data.parsed || null; if (data.note) toast(data.note); } });
const jumps = useTimelineJump({ items, months, load, fetchNewer: (after) => api.timeline({ account: account.value, after }) });
const { jumpedTo, hasNewer, loadingNewer } = jumps;
const views = usePhotoViews({ months, covers, searching, jump: jumps.jump });
const { view, cards, years, monthsByYear, groupBy } = views;
const current = useMonthAtTop(items);
const viewer = useViewer(items);
const narrow = useMediaQuery("(max-width: 640px)"); // phones: the person filter becomes a menu

watch([query, account], () => {
  jumps.reset();
  load();
  if (!searching.value) loadMonths();
}, { immediate: true });

const showRail = computed(() => !searching.value && !cards.value && months.value.length > 2);
const summary = computed(() => (searching.value ? searchSummary(parsed.value, items.value.length) : ""));

function search(text) {
  const { photo, ...rest } = route.query; // eslint-disable-line no-unused-vars
  router.push({ query: { ...rest, q: text || undefined } });
}
</script>

<template>
  <main class="page" :class="{ 'with-rail': showRail }">
    <h1 class="sr-only">{{ query ? "Search results" : "Photos" }}</h1>
    <AccountAlerts />
    <SearchBar :model-value="query" @search="search" />
    <p v-if="summary" class="summary">{{ summary }}</p>
    <div class="toolbar">
      <MemberFilter v-model="account" :accounts="session.accounts" :compact="narrow" />
      <nav v-if="!query && months.length" class="views" aria-label="View by">
        <button v-for="[v, label] in VIEWS" :key="v" type="button" :aria-pressed="view === v" @click="view = v">{{ label }}</button>
      </nav>
      <div id="grid-tools" class="grid-tools"></div>
    </div>

    <template v-if="cards">
      <PeriodCards v-if="view === 'years'" :periods="years" size="year" @pick="views.pickYear" />
      <section v-for="y in monthsByYear" v-else :key="y.year" class="year-block">
        <h2 class="year" :data-year="y.year">{{ y.year }}</h2>
        <PeriodCards :periods="y.months" size="month" @pick="views.pickMonth" />
      </section>
    </template>
    <template v-else>
      <MemoriesStrip v-if="!query && !jumpedTo" />
      <div v-if="hasNewer && !query" class="newer">
        <button class="btn small" :disabled="loadingNewer" @click="jumps.loadNewer">{{ loadingNewer ? "Loading…" : "↑ Show newer photos" }}</button>
      </div>
      <PhotoGrid :items="items" :group-by="groupBy" tools-to="#grid-tools" :loading="loading" :has-more="hasMore" @open="viewer.open" @more="more" />
      <TimelineRail v-if="showRail" :months="months" :current="current" @jump="jumps.jump" />
      <button v-if="jumpedTo && !query" class="btn small primary to-newest" @click="jumps.backToNewest">↑ Back to newest</button>
    </template>

    <div v-if="loaded && !loading && !items.length && !cards" class="empty">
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
/* one row: whose photos · Years Months Days All Photos · layout and Select (from PhotoGrid) */
.toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; margin: 0 0 12px; }
.grid-tools { margin-left: auto; }
.grid-tools:empty { display: none; }
.summary { color: var(--muted); font-size: 13px; margin: -2px 0 10px; }
@media (hover: hover) { .with-rail { padding-right: 56px; } }
.newer { display: flex; justify-content: center; margin: 4px 0 10px; }
/* Years · Months · Days · All Photos */
.views { display: flex; width: max-content; max-width: 100%; padding: 3px; border-radius: 999px; background: var(--surface-2); gap: 2px; }
.views button { border: 0; background: none; color: var(--muted); font: inherit; font-size: 13px; font-weight: 600; padding: 7px 14px;
  border-radius: 999px; cursor: pointer; white-space: nowrap; transition: background 0.15s, color 0.15s; }
.views button[aria-pressed="true"] { background: var(--surface); color: var(--text); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.14); }
@media (max-width: 640px) { /* two rows: the views across the width, then whose photos · layout and Select */
  .views { order: -1; flex-basis: 100%; width: auto; }
  .views button { flex: 1; padding: 7px 4px; font-size: 13px; }
}
.year-block + .year-block { margin-top: 22px; }
.year { font-family: var(--font-display); font-size: 24px; margin: 4px 2px 10px; }
.to-newest { position: fixed; z-index: 30; right: 60px; bottom: calc(16px + var(--tabbar)); box-shadow: var(--shadow); }
.empty { text-align: center; color: var(--muted); padding: 56px 16px; max-width: 460px; margin: 0 auto; }
.empty h2 { font-family: var(--font-display); color: var(--text); margin: 0 0 6px; }
</style>
