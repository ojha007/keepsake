<script setup>
import { ref, watch } from "vue";

const props = defineProps({ modelValue: { type: String, default: "" } });
const emit = defineEmits(["search"]);
const text = ref(props.modelValue);
const input = ref(null);
watch(() => props.modelValue, (v) => { text.value = v; });

function submit() {
  input.value?.blur();
  emit("search", text.value.trim());
}
function clear() {
  text.value = "";
  emit("search", "");
}
</script>

<template>
  <form class="search" role="search" @submit.prevent="submit">
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10.5 3a7.5 7.5 0 0 1 5.9 12.1l4.7 4.7-1.4 1.4-4.7-4.7A7.5 7.5 0 1 1 10.5 3Zm0 2a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11Z" /></svg>
    <input ref="input" v-model="text" type="search" enterkeyhint="search" autocomplete="off"
      placeholder="Try “me and my son at the beach”" aria-label="Search photos" />
    <button v-if="text" type="button" class="icon-btn clear" aria-label="Clear search" @click="clear">×</button>
  </form>
</template>

<style scoped>
.search { position: relative; margin: 18px 0 10px; }
svg { position: absolute; left: 15px; top: 50%; width: 18px; height: 18px; transform: translateY(-50%); fill: var(--muted); }
input { width: 100%; font-size: 16px; padding: 13px 46px; border-radius: 999px; border: 1px solid var(--line);
  background: var(--surface); color: var(--text); -webkit-appearance: none; appearance: none; }
input:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px var(--focus); }
input::-webkit-search-cancel-button { display: none; }
.clear { position: absolute; right: 2px; top: 50%; transform: translateY(-50%); color: var(--muted); }
</style>
