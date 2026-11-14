<script setup>
// A photo's details: where it's from, camera, place, media types, people, and its originals.
// A side panel on wide screens; a bottom sheet on phones that you drag down by its top (or tap ×) to close.
import { computed } from "vue";
import { useRouter } from "vue-router";
import Icon from "@/components/ui/Icon.vue";
import { useDragToClose } from "@/composables/useDragToClose.js";
import { formatBytes, formatLongDate, formatTime } from "@/lib/format.js";
import { accountName } from "@/lib/session.js";

const props = defineProps({
  item: { type: Object, required: true },
  detail: { type: Object, default: null }, // null while loading
  kind: { type: String, required: true },
  albumId: { type: String, default: null },
  restoring: { type: Boolean, default: false },
});
const emit = defineEmits(["close", "restore", "remove-from-album"]);
const router = useRouter();
const drag = useDragToClose(() => emit("close"));

const STATUS = { restoring: "Restoring…", archived: "In deep storage", in_icloud: "Still in iCloud" };
const faces = computed(() => props.detail?.faces || []);
const named = computed(() => [...new Set(faces.value.filter((f) => f.name).map((f) => f.name))]);
const unnamed = computed(() => faces.value.filter((f) => !f.name).length);
const needsRestore = computed(() => (props.detail?.files || []).some((f) => f.status === "archived"));
const mapsUrl = computed(() => (props.detail?.gps ? `https://maps.google.com/?q=${props.detail.gps.lat},${props.detail.gps.lon}` : ""));
</script>

<template>
  <aside class="info" :style="drag.style.value" aria-label="Details">
    <div class="sheet-top" v-on="drag.handlers">
      <div class="grab" aria-hidden="true"></div>
      <div class="sheet-head">
        <div>
          <h2>{{ formatLongDate(item.taken_at) }}</h2>
          <p class="meta">{{ formatTime(item.taken_at) }} · {{ kind }}</p>
        </div>
        <button class="sheet-close" aria-label="Close details" title="Close details" @click="emit('close')" @pointerdown.stop>
          <Icon name="close" :size="18" />
        </button>
      </div>
    </div>

    <dl class="facts">
      <div><dt>From</dt><dd>{{ accountName(item.account) }}'s iCloud</dd></div>
      <div v-if="detail?.camera"><dt>Camera</dt><dd>{{ detail.camera }}</dd></div>
      <div v-if="detail?.location || mapsUrl"><dt>Place</dt><dd>
        <template v-if="detail?.location">{{ detail.location.label }}<br /></template>
        <a v-if="mapsUrl" :href="mapsUrl" target="_blank" rel="noopener">Open in Maps ↗</a></dd></div>
      <div v-if="item.w && item.h"><dt>Size</dt><dd>{{ item.w }} × {{ item.h }}</dd></div>
    </dl>

    <section v-if="detail?.location" class="block">
      <h3>More from here</h3>
      <div class="chips">
        <button v-for="p in [detail.location.town, detail.location.country].filter(Boolean)" :key="p.id" class="chip"
          @click="router.push({ name: 'photos', query: { q: p.name } })">{{ p.name }}</button>
      </div>
    </section>

    <section v-if="detail?.collections?.length" class="block">
      <h3>Media type</h3>
      <div class="chips">
        <RouterLink v-for="c in detail.collections" :key="c.id" class="chip" :to="`/collections/${c.id}`">{{ c.name }}</RouterLink>
      </div>
    </section>

    <section v-if="named.length || unnamed" class="block">
      <h3>People</h3>
      <div class="chips">
        <button v-for="n in named" :key="n" class="chip" @click="router.push({ name: 'photos', query: { q: n } })">{{ n }}</button>
        <RouterLink v-if="unnamed" class="chip muted" to="/people">{{ unnamed }} not named yet</RouterLink>
      </div>
    </section>

    <section v-if="albumId" class="block">
      <button class="btn small ghost danger" @click="emit('remove-from-album')">Remove from this album</button>
    </section>

    <p v-if="item.type === 'video' && detail && !detail.video_url" class="note">This video doesn't have a playable copy yet. Get the original to watch it.</p>

    <section class="block">
      <h3>Originals</h3>
      <p v-if="!detail" class="meta">Loading…</p>
      <template v-else>
        <div v-for="f in detail.files" :key="f.name" class="file">
          <span class="name">{{ f.name }}<span v-if="f.size" class="size"> · {{ formatBytes(f.size) }}</span></span>
          <a v-if="f.url" :href="f.url" download>Download</a>
          <span v-else class="status">{{ STATUS[f.status] || f.status }}</span>
        </div>
        <template v-if="needsRestore">
          <button class="btn primary small" :disabled="restoring" @click="emit('restore')">{{ restoring ? "Requesting…" : "Get originals" }}</button>
          <p class="note">Originals are kept in deep storage. They're ready to download within 12 hours and stay available for 7 days.</p>
        </template>
        <p v-if="detail.archived === false" class="note">This recent photo isn't archived yet: it's still in iCloud, and it's archived once it's older than your "Keep in iCloud" setting.</p>
      </template>
    </section>
  </aside>
</template>

<style scoped>
/* a bottom sheet on phones, a side panel on wide screens */
.info { position: absolute; z-index: 2; right: 0; bottom: 0; left: 0; max-height: var(--sheet); overflow-y: auto; background: #16130f;
  border-radius: 20px 20px 0 0; padding: 0 20px max(20px, env(safe-area-inset-bottom)); box-shadow: 0 -10px 40px rgba(0, 0, 0, 0.5);
  overscroll-behavior: contain; animation: rise 0.22s ease; transition: transform 0.2s ease; }
/* the top of the sheet (handle + date) stays put while its content scrolls, and drags the sheet down */
.sheet-top { position: sticky; top: 0; z-index: 1; margin: 0 -20px 8px; padding: 8px 20px 6px; background: #16130f; touch-action: none; cursor: grab; }
.sheet-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.sheet-close { flex: none; width: 32px; height: 32px; border: 0; border-radius: 50%; display: grid; place-items: center;
  background: #2a241f; color: #f2ede8; cursor: pointer; }
.grab { width: 40px; height: 4px; border-radius: 4px; background: #4a413a; margin: 2px auto 14px; }
@media (min-width: 900px) {
  .info { top: 0; left: auto; width: var(--panel); max-height: none; border-radius: 0; border-left: 1px solid #2a241f; padding: 22px;
    box-shadow: none; animation: slide 0.22s ease; }
  .grab, .sheet-close { display: none; }
  .sheet-top { position: static; margin: 0 0 8px; padding: 0; cursor: default; touch-action: auto; }
}
@keyframes rise { from { transform: translateY(30px); opacity: 0; } }
@keyframes slide { from { transform: translateX(30px); opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .info { animation: none; } }

h2 { font-family: var(--font-display); font-size: 22px; margin: 0 0 2px; }
h3 { font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em; color: #a3958a; margin: 0 0 8px; }
.meta { color: #a3958a; font-size: 13px; margin: 0 0 14px; }
.facts { margin: 0 0 6px; display: grid; gap: 8px; }
.facts div { display: grid; grid-template-columns: 76px 1fr; gap: 10px; font-size: 14px; }
.facts dt { color: #a3958a; }
.facts dd { margin: 0; }
.facts a, .file a { color: #f0956e; font-weight: 600; text-decoration: none; }
.block { border-top: 1px solid #2a241f; padding-top: 14px; margin-top: 14px; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chip { border: 1px solid #3a322c; background: #221d19; color: #f2ede8; padding: 5px 12px; border-radius: 999px; font: inherit; font-size: 13px;
  text-decoration: none; cursor: pointer; }
.chip.muted { color: #a3958a; }
.file { display: flex; justify-content: space-between; gap: 10px; font-size: 13px; padding: 6px 0; }
.name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.size, .status { color: #a3958a; }
.block .btn { margin-top: 8px; }
.note { font-size: 12px; color: #a3958a; margin: 10px 0 0; line-height: 1.45; }
</style>
