<script setup>
import { dismissToast, toasts } from "../lib/session.js";

function act(t) {
  dismissToast(t.id);
  t.action.run();
}
</script>

<template>
  <div class="toasts" role="status" aria-live="polite">
    <TransitionGroup name="toast">
      <div v-for="t in toasts.items" :key="t.id" class="toast" :class="t.kind">
        <span>{{ t.message }}</span>
        <button v-if="t.action" class="act" type="button" @click="act(t)">{{ t.action.label }}</button>
      </div>
    </TransitionGroup>
  </div>
</template>

<style scoped>
.toasts { position: fixed; left: 50%; bottom: calc(max(20px, env(safe-area-inset-bottom)) + var(--tabbar)); transform: translateX(-50%);
  z-index: 60; display: grid; gap: 8px; width: max-content; max-width: calc(100% - 32px); }
.toast { background: var(--text); color: var(--bg); padding: 10px 16px; border-radius: 12px; font-size: 14px; box-shadow: var(--shadow);
  display: flex; align-items: center; gap: 14px; }
.act { border: 0; background: none; color: var(--accent); font: inherit; font-weight: 700; padding: 2px 0; cursor: pointer; }
.toast.error { background: var(--danger); color: #fff; }
.toast-enter-active, .toast-leave-active { transition: opacity 0.2s, transform 0.2s; }
.toast-enter-from, .toast-leave-to { opacity: 0; transform: translateY(8px); }
</style>
