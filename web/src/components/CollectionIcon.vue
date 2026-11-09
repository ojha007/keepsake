<script setup>
import { computed } from "vue";
import { COLLECTION_ICONS } from "../lib/collections.js";

const props = defineProps({ id: { type: String, required: true } });
const parts = computed(() => COLLECTION_ICONS[props.id] || []);
</script>

<template>
  <svg class="cicon" viewBox="0 0 24 24" aria-hidden="true">
    <component :is="tag" v-for="([tag, attrs], i) in parts" :key="i" v-bind="attrs" />
  </svg>
</template>

<style scoped>
.cicon { width: 22px; height: 22px; fill: none; stroke: currentColor; stroke-width: 1.7; stroke-linejoin: round; stroke-linecap: round; flex: none; }
</style>
