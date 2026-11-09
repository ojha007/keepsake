<script setup>
// The viewer's top bar: close, date, and what you can do with this photo (depends on where it is: the library,
// Hidden or Recently Deleted; deleting is for admins).
import Icon from "@/components/ui/Icon.vue";
import { formatDate, formatLongDate, formatTime } from "@/lib/format.js";
import { session } from "@/lib/session.js";

defineProps({
  item: { type: Object, required: true },
  kind: { type: String, required: true },       // "Photo", "Video · 0:12", ...
  position: { type: String, default: "" },       // "3 of 120"
  place: { type: String, default: "library" },   // library | hidden | deleted
  manage: { type: Boolean, default: true },      // offer hide / delete
  infoOpen: { type: Boolean, default: false },
});
const emit = defineEmits(["close", "favourite", "add-to-album", "act", "erase", "toggle-info"]);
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
      <button class="round" title="Add to album" aria-label="Add to album" @click="emit('add-to-album')"><Icon name="album-add" /></button>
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
@media (max-width: 480px) { /* six buttons on a phone: smaller, and a short date */
  .tools { gap: 2px; }
  .tools .round { width: 36px; height: 36px; }
  .title .long { display: none; }
  .title .short { display: block; }
}
</style>
