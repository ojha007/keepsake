<script setup>
// "Install the app": puts Keepsake on the home screen / dock so it opens full-screen like an app.
import { install, promptInstall } from "../lib/install.js";
import { toast } from "../lib/session.js";

async function add() {
  if (await promptInstall()) toast("Keepsake is on your home screen");
}
</script>

<template>
  <section v-if="!install.installed" class="card install">
    <img src="/icon-192.png" alt="" width="52" height="52" />
    <div class="body">
      <h2>Install the app</h2>
      <template v-if="install.prompt">
        <p class="muted">Put Keepsake on your home screen. It opens full-screen, like any other app.</p>
        <button class="btn primary small" @click="add">Install Keepsake</button>
      </template>
      <p v-else-if="install.ios" class="muted">In Safari, tap <b>Share</b> <span aria-hidden="true">⬆︎</span> and then
        <b>Add to Home Screen</b>. Keepsake then opens full-screen, like any other app.</p>
      <p v-else class="muted">Use your browser's menu and choose <b>Install Keepsake</b> or <b>Add to Home screen</b>
        (in Chrome, Edge and Samsung Internet; on iPhone use Safari's Share menu).</p>
    </div>
  </section>
</template>

<style scoped>
.install { display: flex; gap: 14px; align-items: flex-start; }
.install img { border-radius: 12px; flex: none; }
.body { min-width: 0; }
.body h2 { margin-top: 0; }
.body p { margin: 4px 0 10px; }
</style>
