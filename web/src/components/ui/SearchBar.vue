<script setup>
import Icon from "@/components/ui/Icon.vue";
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
    <Icon name="search" :size="20" />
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
