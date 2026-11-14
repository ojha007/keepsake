<script setup>
// Accessible dialog: bottom sheet on phones, centered card on larger screens. Esc or backdrop closes.
import { onBeforeUnmount, onMounted, ref } from "vue";
import { useFocusTrap } from "@/composables/useFocusTrap.js";

defineProps({ title: { type: String, required: true } });
const emit = defineEmits(["close"]);
const dialog = ref(null);
useFocusTrap(dialog, { initial: "input, select, textarea" });
const onKey = (e) => { if (e.key === "Escape") emit("close"); };
onMounted(() => document.addEventListener("keydown", onKey));
onBeforeUnmount(() => document.removeEventListener("keydown", onKey));
</script>

<template>
  <div class="backdrop" @click.self="emit('close')">
    <section ref="dialog" tabindex="-1" class="dialog" role="dialog" aria-modal="true" :aria-label="title">
      <header>
        <h2>{{ title }}</h2>
        <button class="icon-btn" aria-label="Close" @click="emit('close')">×</button>
      </header>
      <slot />
    </section>
  </div>
</template>

<style scoped>
.backdrop { position: fixed; inset: 0; z-index: 50; background: rgba(0, 0, 0, 0.45); display: grid; align-items: end; justify-items: center; }
@media (min-width: 720px) { .backdrop { align-items: center; } }
.dialog { background: var(--surface); width: 100%; max-width: 520px; max-height: 92dvh; overflow-y: auto; border-radius: 20px 20px 0 0;
  padding: 18px 18px max(18px, env(safe-area-inset-bottom)); box-shadow: var(--shadow); }
@media (min-width: 720px) { .dialog { border-radius: 20px; padding: 22px; } }
.dialog:focus { outline: none; }
header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; }
h2 { font-family: var(--font-display); font-size: 21px; margin: 0; }
</style>
