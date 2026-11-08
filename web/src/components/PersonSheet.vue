<script setup>
// Bottom sheet (dialog on desktop) for one person: rename, nicknames, "this is me", hide, merge, their photos.
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import FaceAvatar from "./FaceAvatar.vue";
import PhotoGrid from "./PhotoGrid.vue";
import PhotoViewer from "./PhotoViewer.vue";
import { api } from "../lib/api.js";
import { plural } from "../lib/format.js";
import { toast, toastError } from "../lib/session.js";
import { useViewer } from "../lib/viewer.js";

const props = defineProps({ person: { type: Object, required: true }, people: { type: Array, required: true } });
const emit = defineEmits(["close", "changed"]);

const name = ref(props.person.name);
const aliases = ref(props.person.aliases.join(", "));
const mergeInto = ref("");
const saving = ref(false);
const items = ref([]);
const next = ref(null);
const loading = ref(false);
const viewer = useViewer(items);
const others = computed(() => props.people.filter((p) => p.name && p.id !== props.person.id));

async function loadItems(reset) {
  loading.value = true;
  try {
    const d = await api.personItems(props.person.id, reset ? undefined : next.value);
    items.value = reset ? d.items : [...items.value, ...d.items];
    next.value = d.next;
  } catch (err) {
    toastError(err);
  } finally {
    loading.value = false;
  }
}

async function save(changes, message) {
  saving.value = true;
  try {
    await api.updatePerson(props.person.id, changes);
    toast(message);
    emit("changed");
  } catch (err) {
    toastError(err);
  } finally {
    saving.value = false;
  }
}

const saveDetails = () =>
  save({ name: name.value.trim(), aliases: aliases.value.split(",").map((s) => s.trim()).filter(Boolean) }, "Saved");

async function merge() {
  const target = others.value.find((p) => p.id === mergeInto.value);
  if (!target || !window.confirm(`Move all of these photos to ${target.name}?`)) return;
  try {
    await api.mergePerson(props.person.id, target.id);
    toast(`Merging into ${target.name}…`);
    emit("changed");
  } catch (err) {
    toastError(err);
  }
}

const onKey = (e) => { if (e.key === "Escape" && viewer.index.value < 0) emit("close"); };
onMounted(() => { loadItems(true); document.addEventListener("keydown", onKey); });
onBeforeUnmount(() => document.removeEventListener("keydown", onKey));
</script>

<template>
  <div class="backdrop" @click.self="emit('close')">
    <section class="sheet" role="dialog" aria-modal="true" :aria-label="person.name || 'Unnamed person'">
      <header class="head">
        <div class="avatar"><FaceAvatar :url="person.cover_url" :box="person.cover_box" :size="120" /></div>
        <div>
          <h2>{{ person.name || "Who is this?" }}</h2>
          <p class="muted">{{ plural(person.count, "photo") }}</p>
        </div>
        <button class="icon-btn" aria-label="Close" @click="emit('close')">×</button>
      </header>

      <form @submit.prevent="saveDetails">
        <label class="field"><span>Name</span>
          <input v-model="name" class="input" placeholder="e.g. Mia" autocomplete="off" maxlength="60" />
        </label>
        <label class="field"><span>Nicknames used in search (comma separated)</span>
          <input v-model="aliases" class="input" placeholder="e.g. son, my son" autocomplete="off" />
        </label>
        <div class="actions">
          <button class="btn primary" type="submit" :disabled="saving">Save</button>
          <button class="btn" type="button" :disabled="saving" @click="save({ me: !person.is_me }, person.is_me ? 'Updated' : 'Got it, this is you')">
            {{ person.is_me ? "This isn't me" : "This is me" }}
          </button>
          <button class="btn ghost" type="button" :disabled="saving" @click="save({ hidden: !person.hidden }, person.hidden ? 'Shown again' : 'Hidden')">
            {{ person.hidden ? "Unhide" : "Hide" }}
          </button>
        </div>
      </form>

      <div v-if="others.length" class="merge">
        <label class="field"><span>Same person as someone else? Merge them</span>
          <div class="row">
            <select v-model="mergeInto" class="input">
              <option value="">Choose a person</option>
              <option v-for="p in others" :key="p.id" :value="p.id">{{ p.name }}</option>
            </select>
            <button class="btn" type="button" :disabled="!mergeInto" @click="merge">Merge</button>
          </div>
        </label>
      </div>

      <PhotoGrid :items="items" :loading="loading" :has-more="Boolean(next)" :selectable="false" @open="viewer.open" @more="loadItems(false)" />
    </section>
    <PhotoViewer v-if="viewer.index.value >= 0" :items="items" :index="viewer.index.value" @close="viewer.close" @go="viewer.go" />
  </div>
</template>

<style scoped>
.backdrop { position: fixed; inset: 0; z-index: 30; background: rgba(0, 0, 0, 0.45); display: grid; align-items: end; justify-items: center; }
@media (min-width: 720px) { .backdrop { align-items: center; } }
.sheet { background: var(--surface); width: 100%; max-width: 760px; max-height: 92dvh; overflow-y: auto; border-radius: 20px 20px 0 0;
  padding: 18px 16px; padding-bottom: max(18px, env(safe-area-inset-bottom)); box-shadow: var(--shadow); }
@media (min-width: 720px) { .sheet { border-radius: 20px; padding: 22px; } }
.head { display: flex; align-items: center; gap: 14px; margin-bottom: 16px; }
.head .icon-btn { margin-left: auto; }
.avatar { width: 72px; flex: none; }
h2 { font-family: var(--font-display); margin: 0; font-size: 22px; }
.head p { margin: 0; }
.actions { display: flex; flex-wrap: wrap; gap: 8px; margin: 4px 0 18px; }
.row { display: flex; gap: 8px; }
.row .input { flex: 1; }
.merge { margin-bottom: 8px; }
</style>
