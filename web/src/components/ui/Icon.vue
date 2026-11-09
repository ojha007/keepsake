<script setup>
// <Icon name="trash" />: one of the icons in lib/icons.js, in the current text colour.
// `filled` fills a line icon (e.g. a favourite heart). Icons are decorative: label the button around them.
import { computed } from "vue";
import { ICONS } from "@/lib/icons.js";

const props = defineProps({
  name: { type: String, required: true },
  size: { type: [Number, String], default: 20 },
  filled: { type: Boolean, default: false },
});
const icon = computed(() => {
  const found = ICONS[props.name];
  if (!found && import.meta.env.DEV) console.warn(`unknown icon "${props.name}"`);
  return found || { parts: [] };
});
const paint = computed(() => (icon.value.fill
  ? { fill: "currentColor", stroke: "none" }
  : { fill: props.filled ? "currentColor" : "none", stroke: "currentColor", "stroke-width": icon.value.width || 2,
      "stroke-linecap": "round", "stroke-linejoin": "round" }));
</script>

<template>
  <svg class="icon" :viewBox="`0 0 ${icon.box || 24} ${icon.box || 24}`" :width="size" :height="size" aria-hidden="true" v-bind="paint">
    <component :is="tag" v-for="([tag, attrs], i) in icon.parts" :key="i" v-bind="attrs" />
  </svg>
</template>

<style scoped>
.icon { flex: none; }
</style>
