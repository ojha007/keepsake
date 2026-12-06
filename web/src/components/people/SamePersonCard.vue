<script setup>
// "Same person?": face groups that look alike, one pair at a time. Yes merges them; No is remembered.
// Face grouping is careful, so one person often ends up in several groups (a child at different ages);
// a few taps here bring their photos together, and searches by name find them all.
import { computed, onMounted, ref } from "vue";
import FaceAvatar from "@/components/people/FaceAvatar.vue";
import { api } from "@/lib/api.js";
import { plural } from "@/lib/format.js";
import { toast, toastError } from "@/lib/session.js";

const emit = defineEmits(["merged"]);
const pairs = ref([]);
const total = ref(0);
const busy = ref(false);
const done = ref(0);
const pair = computed(() => pairs.value[0] || null);

async function load() {
  try {
    const r = await api.faceSuggestions();
    pairs.value = r.pairs;
    total.value = r.total;
  } catch {
    pairs.value = []; // suggestions are a nicety: say nothing if they can't load
  }
}
onMounted(load);

const label = (p) => p.name || "Unnamed";

async function answer(kind) {
  const p = pair.value;
  if (!p || busy.value) return;
  busy.value = true;
  try {
    if (kind === "same") {
      await api.mergePerson(p.from.id, p.into.id);
      toast(p.into.name ? `Added ${plural(p.from.count, "photo")} to ${p.into.name}` : "Merged");
      emit("merged");
    } else if (kind === "different") {
      await api.notSamePerson(p.from.id, p.into.id);
    }
    // A merge changes later pairs too (one side may now be part of someone else), so drop any that mention it.
    const gone = kind === "same" ? p.from.id : null;
    pairs.value = pairs.value.slice(1).map((q) => (gone && q.into.id === gone ? { ...q, into: p.into } : q))
      .map((q) => (gone && q.from.id === gone ? { ...q, from: p.into } : q))
      .filter((q) => q.from.id !== q.into.id);
    total.value = Math.max(0, total.value - 1);
    done.value += 1;
    if (!pairs.value.length && total.value > 0) await load();
  } catch (err) {
    toastError(err);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section v-if="pair" class="same card" aria-labelledby="same-h">
    <div class="text">
      <h2 id="same-h">Same person?</h2>
      <p class="muted">
        <template v-if="pair.into.name">Are these photos of <b>{{ pair.into.name }}</b> too?</template>
        <template v-else>These two groups of faces look alike.</template>
        <span v-if="total > 1" class="left"> {{ total }} to check.</span>
      </p>
    </div>
    <div class="faces">
      <div class="who">
        <FaceAvatar :url="pair.from.cover_url" :box="pair.from.cover_box" :size="120" />
        <span class="name">{{ label(pair.from) }}</span>
        <span class="count muted">{{ plural(pair.from.count, "photo") }}</span>
      </div>
      <span class="eq" aria-hidden="true">=?</span>
      <div class="who">
        <FaceAvatar :url="pair.into.cover_url" :box="pair.into.cover_box" :size="120" />
        <span class="name">{{ label(pair.into) }}</span>
        <span class="count muted">{{ plural(pair.into.count, "photo") }}</span>
      </div>
    </div>
    <div class="actions">
      <button class="btn primary small" :disabled="busy" @click="answer('same')">Same person</button>
      <button class="btn small" :disabled="busy" @click="answer('different')">Not the same</button>
      <button class="btn ghost small" :disabled="busy" @click="answer('skip')">Skip</button>
    </div>
  </section>
</template>

<style scoped>
.same { display: grid; grid-template-columns: 1fr auto; align-items: center; gap: 12px 24px; padding: 16px 18px;
  margin-bottom: 22px; border: 1px solid var(--line); border-radius: 16px; background: var(--surface); }
.text h2 { margin: 0 0 4px; font-size: 17px; }
.text p { margin: 0; max-width: 46ch; }
.faces { display: flex; align-items: center; gap: 14px; grid-row: span 2; }
.who { display: grid; justify-items: center; gap: 2px; width: 96px; }
.who :deep(.face) { width: 84px; }
.name { font-weight: 600; font-size: 14px; max-width: 96px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.count { font-size: 12px; }
.eq { color: var(--muted); font-size: 18px; font-weight: 600; }
.actions { display: flex; flex-wrap: wrap; gap: 8px; }
@media (max-width: 620px) {
  .same { grid-template-columns: 1fr; }
  .faces { grid-row: auto; justify-content: center; }
  .actions { justify-content: center; }
}
</style>
