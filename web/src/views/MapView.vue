<script setup>
// Map: every photo with a location, grouped into clusters. Below the map: the photos in view.
import { onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import "leaflet.markercluster";
import "leaflet.markercluster/dist/MarkerCluster.css";
import MemberFilter from "@/components/ui/MemberFilter.vue";
import PhotoGrid from "@/components/photos/PhotoGrid.vue";
import PhotoViewer from "@/components/viewer/PhotoViewer.vue";
import { api } from "@/lib/api.js";
import { plural } from "@/lib/format.js";
import { session, setAccountFilter, toastError } from "@/lib/session.js";
import { useViewer } from "@/composables/useViewer.js";

const MAX_IN_VIEW = 60;
const el = ref(null);
const map = shallowRef(null);
const points = ref([]); // [id, lat, lon, date]
const inView = ref([]);
const items = ref([]);
const loading = ref(true);
const account = ref(session.account);
const viewer = useViewer(items);
let cluster = null;
let pending = 0;

const dot = L.divIcon({ className: "photo-dot", iconSize: [14, 14] });

function draw() {
  if (!map.value) return;
  cluster?.remove();
  cluster = L.markerClusterGroup({
    showCoverageOnHover: false, maxClusterRadius: 50,
    iconCreateFunction: (c) => L.divIcon({ html: `<span>${c.getChildCount()}</span>`, className: "photo-cluster", iconSize: [40, 40] }),
  });
  for (const [id, lat, lon] of points.value) cluster.addLayer(L.marker([lat, lon], { icon: dot, keyboard: false, photoId: id }));
  cluster.addTo(map.value);
  if (points.value.length) map.value.fitBounds(L.latLngBounds(points.value.map(([, a, b]) => [a, b])).pad(0.1), { maxZoom: 12 });
  refreshInView();
}

async function refreshInView() {
  if (!map.value) return;
  const b = map.value.getBounds();
  const ids = points.value.filter(([, lat, lon]) => b.contains([lat, lon]))
    .sort((x, y) => (x[3] < y[3] ? 1 : -1)).map(([id]) => id);
  inView.value = ids;
  const req = ++pending;
  try {
    const d = ids.length ? await api.itemsByIds(ids.slice(0, MAX_IN_VIEW).slice(0, 100)) : { items: [] };
    if (req === pending) items.value = d.items;
  } catch (err) {
    toastError(err);
  }
}

async function load() {
  loading.value = true;
  try {
    points.value = (await api.mapPoints(account.value)).points;
    draw();
  } catch (err) {
    toastError(err);
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  map.value = L.map(el.value, { zoomControl: true, worldCopyJump: true }).setView([-25, 134], 3);
  // OpenStreetMap's tile policy requires a Referer. The site sends none by default (Referrer-Policy: same-origin),
  // so tiles get just the app's origin (never the page path); everything else keeps the stricter policy.
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    referrerPolicy: "strict-origin-when-cross-origin", crossOrigin: false,
    maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map.value);
  map.value.on("moveend", refreshInView);
  load();
});
onBeforeUnmount(() => map.value?.remove());
watch(account, (a) => { setAccountFilter(a); load(); });
</script>

<template>
  <main class="page">
    <div class="head">
      <h1 class="section-title">Map</h1>
      <MemberFilter v-model="account" :accounts="session.accounts" />
    </div>
    <div ref="el" class="map" role="region" aria-label="Map of photos"></div>
    <p class="muted small">
      <template v-if="loading">Loading places…</template>
      <template v-else-if="!points.length">No photos with a location yet. Photos taken on a phone with location turned on appear here.</template>
      <template v-else>{{ plural(inView.length, "photo") }} in this area{{ inView.length > MAX_IN_VIEW ? ` (showing the newest ${MAX_IN_VIEW}; zoom in for more)` : "" }}</template>
    </p>
    <PhotoGrid :items="items" @open="viewer.open" />
    <PhotoViewer v-if="viewer.index.value >= 0" :items="items" :index="viewer.index.value" @close="viewer.close" @go="viewer.go" />
  </main>
</template>

<style scoped>
.head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 10px; }
.map { height: min(60dvh, 560px); border-radius: var(--radius); overflow: hidden; border: 1px solid var(--line); background: var(--surface-2); z-index: 0; }
.small { font-size: 13px; margin: 8px 0 12px; }
:deep(.photo-dot) { background: var(--accent); border: 2px solid #fff; border-radius: 50%; box-shadow: 0 1px 4px rgba(0, 0, 0, 0.35); }
:deep(.photo-cluster) { background: var(--accent); border: 3px solid #fff; border-radius: 50%;
  color: var(--accent-text); font-weight: 700; font-size: 13px; display: grid; place-items: center; box-shadow: 0 2px 6px rgba(0, 0, 0, 0.3); }
:deep(.leaflet-control-attribution a) { color: #005a80; } /* the attribution sits on the light map in either theme */
</style>
