<script setup>
// The viewer's top bar: close, date, and what you can do with this photo (depends on where it is: the library,
// Hidden or Recently Deleted; deleting is for admins).
import { onBeforeUnmount, ref, watch } from "vue";
import Icon from "@/components/ui/Icon.vue";
import { formatDate, formatLongDate, formatTime } from "@/lib/format.js";
import { session } from "@/lib/session.js";

const props = defineProps({
  item: { type: Object, required: true },
  kind: { type: String, required: true },       // "Photo", "Video · 0:12", ...
  position: { type: String, default: "" },       // "3 of 120"
  place: { type: String, default: "library" },   // library | hidden | deleted
  manage: { type: Boolean, default: true },      // offer hide / delete
  infoOpen: { type: Boolean, default: false },
  slideshow: { type: Boolean, default: false },  // offer a slideshow (more than one photo)
});
const emit = defineEmits(["close", "favourite", "add-to-album", "act", "erase", "toggle-info", "share", "slideshow", "download"]);

// the ⋯ menu: things you do less often, so the bar fits on a phone
const menu = ref(false);
const root = ref(null);
function pick(what) {
  menu.value = false;
  emit(what);
}
const outside = (e) => { if (!root.value?.contains(e.target)) menu.value = false; };
watch(menu, (on) => (on ? document.addEventListener("pointerdown", outside, true) : document.removeEventListener("pointerdown", outside, true)));
watch(() => props.item.id, () => { menu.value = false; });
onBeforeUnmount(() => document.removeEventListener("pointerdown", outside, true));
</script>

<template>
  <header class="bar top">
    <button class="round" aria-label="Close" title="Close (Esc)" @click="emit('close')"><Icon name="close" /></button>
    <div class="title">
      <b class="long">{{ formatLongDate(item.taken_at) }}</b>
      <b class="short">{{ formatDate(item.taken_at) }}</b>
      <span>{{ formatTime(item.taken_at) }} · {{ kind }}<template v-if="position"> · {{ position }}</template></span>
    </div>
    <div class="tools">
      <button class="round" :class="{ on: item.fav }" :aria-pressed="item.fav" :title="item.fav ? 'Unfavourite (F)' : 'Favourite (F)'"
        @click="emit('favourite')"><Icon name="heart" :filled="item.fav" /></button>
      <template v-if="manage">
        <button v-if="place === 'library'" class="round" title="Hide" aria-label="Hide" @click="emit('act', 'hide')"><Icon name="hide" /></button>
        <button v-else-if="place === 'hidden'" class="round" title="Unhide" aria-label="Unhide" @click="emit('act', 'unhide')"><Icon name="show" /></button>
        <button v-else class="round" title="Recover" aria-label="Recover" @click="emit('act', 'recover')"><Icon name="recover" /></button>
        <button v-if="session.admin && place !== 'deleted'" class="round" title="Delete (Del)" aria-label="Delete"
          @click="emit('act', 'delete')"><Icon name="trash" /></button>
        <button v-else-if="place === 'deleted'" class="round danger" title="Erase for good" aria-label="Erase for good"
          @click="emit('erase')"><Icon name="erase" /></button>
      </template>
      <button class="round" :class="{ on: infoOpen }" :aria-pressed="infoOpen" title="Details (I)" aria-label="Details"
        @click="emit('toggle-info')"><Icon name="info" /></button>
      <div ref="root" class="more">
        <button class="round" :class="{ on: menu }" aria-label="More" title="More" aria-haspopup="menu" :aria-expanded="menu"
          @click="menu = !menu"><Icon name="more" /></button>
        <div v-if="menu" class="menu" role="menu" @keydown.esc.stop="menu = false">
          <button role="menuitem" @click="pick('share')"><Icon name="share" :size="18" /> Share</button>
          <button v-if="slideshow" role="menuitem" @click="pick('slideshow')"><Icon name="play" :size="18" /> Slideshow</button>
          <button role="menuitem" @click="pick('add-to-album')"><Icon name="album-add" :size="18" /> Add to album</button>
          <button role="menuitem" @click="pick('download')"><Icon name="download" :size="18" /> Download</button>
        </div>
      </div>
    </div>
  </header>
</template>

<style scoped>
.top { position: absolute; top: 0; left: 0; right: 0; display: flex; align-items: center; gap: 12px;
  padding: max(10px, env(safe-area-inset-top)) 12px 28px; background: linear-gradient(rgba(0, 0, 0, 0.6), transparent); }
.title { flex: 1; min-width: 0; display: grid; line-height: 1.25; }
.title b { font-family: var(--font-display); font-size: 17px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.title span { font-size: 12px; color: rgba(242, 237, 232, 0.72); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tools { display: flex; gap: 6px; }
.title .short { display: none; }
.more { position: relative; }
.menu { position: absolute; right: 0; top: calc(100% + 8px); min-width: 190px; padding: 6px; border-radius: 14px; z-index: 3;
  background: rgba(30, 26, 23, 0.96); border: 1px solid rgba(255, 255, 255, 0.1); box-shadow: 0 12px 32px rgba(0, 0, 0, 0.45);
  display: grid; backdrop-filter: blur(12px); }
.menu button { display: flex; align-items: center; gap: 12px; padding: 11px 12px; border: 0; border-radius: 10px; background: none;
  color: #f2ede8; font: inherit; font-size: 15px; text-align: left; cursor: pointer; }
.menu button:hover, .menu button:focus-visible { background: rgba(255, 255, 255, 0.1); outline: none; }
@media (max-width: 480px) { /* six buttons on a phone: smaller, and a short date */
  .tools { gap: 2px; }
  .tools .round { width: 36px; height: 36px; }
  .title .long { display: none; }
  .title .short { display: block; }
}
</style>
