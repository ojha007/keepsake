<script setup>
// The search box, with suggestions as you type: people, media types, years and recent searches (lib/suggest.js).
// Arrow keys move through them, Enter picks one (or searches what you typed), Esc closes them.
import { computed, ref, watch } from "vue";
import Icon from "@/components/ui/Icon.vue";
import { api } from "@/lib/api.js";
import { forgetSearches, recentSearches, rememberSearch, suggest } from "@/lib/suggest.js";

const props = defineProps({ modelValue: { type: String, default: "" } });
const emit = defineEmits(["search"]);
const text = ref(props.modelValue);
const input = ref(null);
const open = ref(false);
const active = ref(-1);
const sources = ref({ people: [], types: [], places: [], years: [], recent: recentSearches() });
watch(() => props.modelValue, (v) => { text.value = v; });

// what to suggest from: loaded once, the first time the box is used
let loaded = false;
async function load() {
  sources.value.recent = recentSearches();
  if (loaded) return;
  loaded = true;
  const [people, types, months, places] = await Promise.allSettled([api.people(), api.collections(), api.timelineMonths(),
    api.locations()]);
  sources.value = {
    ...sources.value,
    people: people.value?.people || [],
    types: types.value?.collections || [],
    places: places.value?.places || [],
    years: [...new Set((months.value?.months || []).map(([m]) => m.slice(0, 4)))],
  };
}

const list = computed(() => suggest(text.value, sources.value));
const showList = computed(() => open.value && list.value.length > 0);
watch(list, () => { active.value = -1; });

function search(q) {
  const value = q.trim();
  text.value = value;
  open.value = false;
  input.value?.blur();
  rememberSearch(value);
  emit("search", value);
}
const submit = () => search(active.value >= 0 ? list.value[active.value].value : text.value);
function clear() {
  text.value = "";
  emit("search", "");
  input.value?.focus();
}
function clearRecent() {
  forgetSearches();
  sources.value = { ...sources.value, recent: [] };
}
function onFocus() {
  open.value = true;
  load();
}
function onKey(e) {
  if (!showList.value) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    const n = list.value.length;
    active.value = (active.value + (e.key === "ArrowDown" ? 1 : n - 1 + (active.value < 0 ? 1 : 0))) % n;
  } else if (e.key === "Escape") {
    open.value = false;
  }
}
</script>

<template>
  <form class="search" role="search" @submit.prevent="submit">
    <Icon name="search" :size="20" />
    <input ref="input" v-model="text" type="search" enterkeyhint="search" autocomplete="off" role="combobox"
      :aria-expanded="showList" aria-controls="search-suggestions" aria-autocomplete="list"
      :aria-activedescendant="active >= 0 ? `suggestion-${active}` : undefined"
      placeholder="Try “me and my son at the beach”" aria-label="Search photos"
      @focus="onFocus" @input="open = true" @blur="open = false" @keydown="onKey" />
    <button v-if="text" type="button" class="icon-btn clear" aria-label="Clear search" @click="clear">×</button>

    <ul v-if="showList" id="search-suggestions" class="suggestions" role="listbox" aria-label="Suggestions">
      <li v-for="(s, i) in list" :id="`suggestion-${i}`" :key="s.kind + s.value" role="option" :aria-selected="i === active"
        :class="{ active: i === active }" @pointerdown.prevent="search(s.value)" @pointerenter="active = i">
        <Icon :name="s.icon" :size="18" class="kind" />
        <span class="label">{{ s.label }}<span v-if="s.hint" class="hint"> · {{ s.hint }}</span></span>
        <span class="what">{{ { recent: "Recent", person: "Person", place: "Place", type: "Media type", year: "Year" }[s.kind] }}</span>
      </li>
      <li v-if="!text.trim() && sources.recent.length" class="forget" role="presentation">
        <button type="button" @pointerdown.prevent="clearRecent">Clear recent searches</button>
      </li>
    </ul>
  </form>
</template>

<style scoped>
.search { position: relative; z-index: 6; margin: 18px 0 10px; }
@media (max-width: 640px) { .search { margin: 12px 0 8px; } input { padding-block: 11px; } }
.search > svg { position: absolute; left: 15px; top: 50%; width: 18px; height: 18px; transform: translateY(-50%); fill: var(--muted); }
input { width: 100%; font-size: 16px; padding: 13px 46px; border-radius: 999px; border: 1px solid var(--line);
  background: var(--surface); color: var(--text); -webkit-appearance: none; appearance: none; }
input:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px var(--focus); }
input::-webkit-search-cancel-button { display: none; }
.clear { position: absolute; right: 2px; top: 50%; transform: translateY(-50%); color: var(--muted); }
.suggestions { position: absolute; left: 0; right: 0; top: calc(100% + 6px); margin: 0; padding: 6px; list-style: none;
  background: var(--surface); border: 1px solid var(--line); border-radius: 18px; box-shadow: var(--shadow);
  max-height: min(60vh, 420px); overflow-y: auto; animation: drop 0.14s ease; }
@keyframes drop { from { opacity: 0; transform: translateY(-4px); } }
li[role="option"] { display: flex; align-items: center; gap: 12px; padding: 10px 12px; border-radius: 12px; cursor: pointer; }
li.active { background: var(--surface-2); }
.kind { color: var(--accent); }
.label { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 15px; }
.hint, .what { color: var(--muted); font-size: 12px; }
.what { flex: none; }
.forget { display: flex; justify-content: flex-end; padding: 4px 6px 2px; }
.forget button { border: 0; background: none; color: var(--muted); font: inherit; font-size: 12px; cursor: pointer; padding: 4px; }
@media (prefers-reduced-motion: reduce) { .suggestions { animation: none; } }
</style>
