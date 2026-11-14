<script setup>
// "Everyone / Amir / Partner" filter over the household's iCloud accounts: buttons, or (compact) a menu that takes
// less room on a phone.
defineProps({
  accounts: { type: Array, required: true },
  modelValue: { type: String, default: "all" },
  compact: { type: Boolean, default: false },
});
const emit = defineEmits(["update:modelValue"]);
</script>

<template>
  <template v-if="accounts.length > 1">
    <label v-if="compact" class="pick">
      <span class="sr-only">Whose photos</span>
      <select :value="modelValue" @change="emit('update:modelValue', $event.target.value)">
        <option value="all">Everyone</option>
        <option v-for="a in accounts" :key="a.id" :value="a.id">{{ a.name }}</option>
      </select>
    </label>
    <div v-else class="seg" role="group" aria-label="Whose photos">
      <button type="button" :aria-pressed="modelValue === 'all'" @click="emit('update:modelValue', 'all')">Everyone</button>
      <button v-for="a in accounts" :key="a.id" type="button" :aria-pressed="a.id === modelValue" @click="emit('update:modelValue', a.id)">
        {{ a.name }}
      </button>
    </div>
  </template>
</template>

<style scoped>
.seg { display: flex; gap: 6px; flex-wrap: wrap; }
button { border: 1px solid var(--line); background: var(--surface); padding: 5px 13px; border-radius: 999px; font-size: 13px; }
button[aria-pressed="true"] { background: var(--text); color: var(--bg); border-color: var(--text); }
.pick select { -webkit-appearance: none; appearance: none; font: inherit; font-size: 13px; font-weight: 600; color: var(--text);
  border: 1px solid var(--line); border-radius: 999px; padding: 6px 28px 6px 12px; max-width: 140px; cursor: pointer;
  background: var(--surface) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='6'%3E%3Cpath d='M1 1l4 4 4-4' fill='none' stroke='%23888' stroke-width='1.6'/%3E%3C/svg%3E") no-repeat right 11px center; }
.pick select:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
</style>
