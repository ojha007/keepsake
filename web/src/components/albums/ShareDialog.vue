<script setup>
// Share an album with a link that works without an account, e.g. for grandparents. Links expire on
// their own and can be turned off any time. People's names, places and other family photos stay private.
import { onMounted, ref } from "vue";
import ModalDialog from "@/components/ui/ModalDialog.vue";
import { api } from "@/lib/api.js";
import { plural } from "@/lib/format.js";
import { toast, toastError } from "@/lib/session.js";

const props = defineProps({ album: { type: Object, required: true } });
const emit = defineEmits(["close"]);
const DAYS = [[1, "1 day"], [7, "1 week"], [30, "30 days"], [90, "90 days"]];
const days = ref(30);
const shares = ref(null);
const busy = ref(false);
const fresh = ref(null); // the link just made

const linkFor = (token) => `${location.origin}/s/${token}`;
const until = (t) => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

async function load() {
  try {
    shares.value = (await api.shares(props.album.id)).shares;
  } catch (err) {
    toastError(err);
    shares.value = [];
  }
}
onMounted(load);

async function create() {
  busy.value = true;
  try {
    const s = await api.createShare(props.album.id, days.value);
    fresh.value = s;
    await load();
    await copy(s.token, true);
  } catch (err) {
    toastError(err);
  } finally {
    busy.value = false;
  }
}

async function copy(token, quiet = false) {
  try {
    await navigator.clipboard.writeText(linkFor(token));
    toast("Link copied");
  } catch {
    if (!quiet) toast("Couldn't copy. Select the link and copy it.");
  }
}

async function send(token) {
  try {
    await navigator.share({ title: props.album.name, text: `Photos: ${props.album.name}`, url: linkFor(token) });
  } catch { /* closed the share sheet */ }
}

async function turnOff(s) {
  if (!window.confirm("Turn off this link? Anyone who has it won't be able to see the album any more.")) return;
  try {
    await api.deleteShare(props.album.id, s.token);
    if (fresh.value?.token === s.token) fresh.value = null;
    toast("Link turned off");
    await load();
  } catch (err) {
    toastError(err);
  }
}
const canShare = typeof navigator !== "undefined" && "share" in navigator;
</script>

<template>
  <ModalDialog :title="`Share “${album.name}”`" @close="emit('close')">
    <p class="muted">Anyone with the link can see and download this album's photos without signing in. They won't see
      people's names, places or any of your other photos.</p>

    <div v-if="fresh" class="fresh">
      <label class="field"><span>Your link (works until {{ until(fresh.expires) }})</span>
        <input class="input" :value="linkFor(fresh.token)" readonly @focus="$event.target.select()" />
      </label>
      <div class="row">
        <button class="btn small primary" @click="copy(fresh.token)">Copy link</button>
        <button v-if="canShare" class="btn small" @click="send(fresh.token)">Send…</button>
      </div>
    </div>
    <div v-else class="make">
      <label class="field inline"><span>Link works for</span>
        <select v-model.number="days" class="input">
          <option v-for="[d, label] in DAYS" :key="d" :value="d">{{ label }}</option>
        </select>
      </label>
      <button class="btn primary" :disabled="busy" @click="create">{{ busy ? "Making link…" : "Make a link" }}</button>
    </div>

    <template v-if="shares && shares.length">
      <h3>Links for this album</h3>
      <ul class="links">
        <li v-for="s in shares" :key="s.token">
          <div>
            <b>…/s/{{ s.token.slice(0, 6) }}…</b>
            <span class="muted small">Until {{ until(s.expires) }} · opened {{ plural(s.views || 0, "time") }}</span>
          </div>
          <div class="row">
            <button class="btn small ghost" @click="copy(s.token)">Copy</button>
            <button class="btn small ghost danger" @click="turnOff(s)">Turn off</button>
          </div>
        </li>
      </ul>
    </template>
    <button v-if="fresh" class="btn small ghost another" @click="fresh = null">Make another link</button>
  </ModalDialog>
</template>

<style scoped>
.fresh, .make { background: var(--surface-2); border-radius: 14px; padding: 12px; margin: 12px 0; }
.make { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; }
.field.inline { display: flex; align-items: center; gap: 10px; margin: 0; }
.field.inline .input { width: auto; }
.fresh .input { font-size: 14px; }
.row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }
h3 { font-size: 14px; margin: 16px 0 6px; }
.links { list-style: none; padding: 0; margin: 0; }
.links li { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 6px; padding: 8px 0;
  border-top: 1px solid var(--line); }
.links li > div:first-child { display: grid; font-size: 14px; }
.links .row { margin: 0; }
.small { font-size: 12px; }
.another { margin-top: 10px; }
</style>
