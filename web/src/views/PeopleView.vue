<script setup>
// People: faces grouped automatically. Name them, add nicknames, mark yourself, merge duplicates.
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import FaceAvatar from "@/components/people/FaceAvatar.vue";
import PersonSheet from "@/components/people/PersonSheet.vue";
import SamePersonCard from "@/components/people/SamePersonCard.vue";
import { api } from "@/lib/api.js";
import { plural } from "@/lib/format.js";
import { toastError } from "@/lib/session.js";
import { usePageTitle } from "@/lib/pageTitle.js";

const route = useRoute();
const router = useRouter();
const people = ref([]);
const showAll = ref(false);
const loading = ref(true);

async function load() {
  loading.value = true;
  try {
    people.value = (await api.people({ all: showAll.value })).people;
  } catch (err) {
    toastError(err);
  } finally {
    loading.value = false;
  }
}
watch(showAll, load, { immediate: true });

const selected = computed(() => people.value.find((p) => p.id === route.params.id) || null);
usePageTitle(() => selected.value?.name);
const open = (p) => router.push({ name: "people", params: { id: p.id } });
const close = () => router.push({ name: "people" });
function onChanged() {
  close();
  load();
}
</script>

<template>
  <main class="page">
    <h1 class="section-title">People</h1>
    <p class="intro muted">
      Keepsake groups faces automatically. Name the people you know and add nicknames like <b>son</b> or <b>Grandma</b>,
      so searches like “Grandma at the beach” work. Tap <b>This is me</b> on your own face.
    </p>
    <SamePersonCard @merged="load" />
    <label class="check"><input v-model="showAll" type="checkbox" /> Include people seen only once or twice</label>

    <p v-if="loading" class="muted">Loading…</p>
    <p v-else-if="!people.length" class="empty muted">No faces yet. They appear as photos are indexed.</p>
    <div v-else class="people">
      <button v-for="p in people" :key="p.id" type="button" class="person" @click="open(p)">
        <FaceAvatar :url="p.cover_url" :box="p.cover_box" />
        <span class="name" :class="{ unnamed: !p.name }">{{ p.name ? p.name + (p.is_me ? " (you)" : "") : "Add a name" }}</span>
        <span class="count">{{ plural(p.count, "photo") }}</span>
      </button>
    </div>

    <PersonSheet v-if="selected" :key="selected.id" :person="selected" :people="people" @close="close" @changed="onChanged" />
  </main>
</template>

<style scoped>
.intro { max-width: 680px; margin: 0 0 10px; }
.check { color: var(--muted); font-size: 13px; margin-bottom: 18px; }
.people { display: grid; grid-template-columns: repeat(auto-fill, minmax(108px, 1fr)); gap: 20px 14px; }
.person { border: 0; background: transparent; padding: 0; text-align: center; display: grid; gap: 2px; }
.name { margin-top: 6px; font-weight: 600; font-size: 14px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.name.unnamed { color: var(--accent); font-weight: 500; }
.count { color: var(--muted); font-size: 12px; }
.empty { padding: 40px 0; }
</style>
