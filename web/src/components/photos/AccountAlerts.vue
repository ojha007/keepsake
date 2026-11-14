<script setup>
// Banners above the library when an iCloud account needs attention: it needs reconnecting, or its sign-in runs
// out within a week.
import { computed } from "vue";
import { session } from "@/lib/session.js";

const WEEK = 7 * 86400;
const nowSeconds = () => Date.now() / 1000;
const broken = computed(() => session.accounts.filter((a) => ["needs_reconnect", "failed"].includes(a.status)));
const expiring = computed(() => session.accounts.filter((a) => a.status === "linked" && a.session_expires
  && a.session_expires - nowSeconds() < WEEK));
const daysLeft = (a) => Math.max(0, Math.round((a.session_expires - nowSeconds()) / 86400));
</script>

<template>
  <div v-for="a in broken" :key="a.id" class="banner" role="status">
    <span><b>{{ a.name }}'s iCloud</b> needs reconnecting<span class="why">, so new photos aren't being archived</span>.</span>
    <RouterLink v-if="session.admin" to="/settings" class="btn small">Fix it</RouterLink>
    <span v-else class="muted">Ask a family admin to reconnect it.</span>
  </div>
  <div v-for="a in expiring" :key="'x' + a.id" class="banner soon" role="status">
    <span v-if="daysLeft(a) > 0"><b>{{ a.name }}'s iCloud</b> sign-in runs out in {{ daysLeft(a) }} day{{ daysLeft(a) === 1 ? "" : "s" }}<span class="why">. Reconnect to keep archiving</span>.</span>
    <span v-else><b>{{ a.name }}'s iCloud</b> sign-in has run out<span class="why">. Reconnect to keep archiving</span>.</span>
    <RouterLink v-if="session.admin" to="/settings" class="btn small">Reconnect</RouterLink>
    <span v-else class="muted">Ask a family admin to reconnect it.</span>
  </div>
</template>

<style scoped>
.banner { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin-top: 14px;
  padding: 10px 14px; border-radius: 12px; background: color-mix(in srgb, var(--danger) 10%, var(--surface)); border: 1px solid color-mix(in srgb, var(--danger) 30%, transparent); font-size: 14px; }
@media (max-width: 640px) {
  .banner { flex-wrap: nowrap; padding: 8px 8px 8px 12px; font-size: 13px; line-height: 1.35; margin-top: 10px; }
  .banner > :first-child { flex: 1; min-width: 0; }
  .banner .btn { flex: none; }
  .banner .muted { display: none; }
  .why { display: none; }
}
.banner.soon { background: color-mix(in srgb, #c98a1b 12%, var(--surface)); border-color: color-mix(in srgb, #c98a1b 35%, transparent); }
</style>
