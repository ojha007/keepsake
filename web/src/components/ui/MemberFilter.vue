<script setup>
// "Everyone / Amir / Partner" filter over the household's iCloud accounts.
defineProps({ accounts: { type: Array, required: true }, modelValue: { type: String, default: "all" } });
const emit = defineEmits(["update:modelValue"]);
</script>

<template>
  <div v-if="accounts.length > 1" class="seg" role="group" aria-label="Whose photos">
    <button type="button" :aria-pressed="modelValue === 'all'" @click="emit('update:modelValue', 'all')">Everyone</button>
    <button v-for="a in accounts" :key="a.id" type="button" :aria-pressed="a.id === modelValue" @click="emit('update:modelValue', a.id)">
      {{ a.name }}
    </button>
  </div>
</template>

<style scoped>
.seg { display: flex; gap: 6px; flex-wrap: wrap; }
button { border: 1px solid var(--line); background: var(--surface); padding: 5px 13px; border-radius: 999px; font-size: 13px; }
button[aria-pressed="true"] { background: var(--text); color: var(--bg); border-color: var(--text); }
</style>
