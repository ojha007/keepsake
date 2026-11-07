<script setup>
import { RouterLink } from "vue-router";
</script>

<template>
  <header class="top">
    <RouterLink to="/" class="brand" aria-label="Keepsake home">
      <img src="/icon.svg" alt="" width="28" height="28" />
      <span>Keepsake</span>
    </RouterLink>
    <nav class="tabs" aria-label="Main">
      <RouterLink to="/" class="tab" :class="{ active: $route.name === 'photos' }">Photos</RouterLink>
      <RouterLink to="/people" class="tab" :class="{ active: $route.name === 'people' }">People</RouterLink>
      <RouterLink to="/albums" class="tab" :class="{ active: ['albums', 'album'].includes($route.name) }">Albums</RouterLink>
      <RouterLink to="/map" class="tab" :class="{ active: $route.name === 'map' }">Map</RouterLink>
    </nav>
    <RouterLink to="/settings" class="icon-btn settings" :class="{ active: $route.name === 'settings' }" aria-label="Settings" title="Settings">
      <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path fill="currentColor" d="M12 15.5a3.5 3.5 0 1 1 0-7 3.5 3.5 0 0 1 0 7Zm7.43-2.53a7.8 7.8 0 0 0 0-1.94l2.03-1.58a.5.5 0 0 0 .12-.64l-1.92-3.32a.5.5 0 0 0-.6-.22l-2.39.96a7.3 7.3 0 0 0-1.68-.97l-.36-2.54A.5.5 0 0 0 14.13 2h-3.84a.5.5 0 0 0-.5.42l-.36 2.54c-.6.24-1.17.57-1.68.97l-2.39-.96a.5.5 0 0 0-.6.22L2.84 8.51a.5.5 0 0 0 .12.64l2.03 1.58a7.8 7.8 0 0 0 0 1.94L2.96 14.25a.5.5 0 0 0-.12.64l1.92 3.32c.13.22.39.31.6.22l2.39-.96c.51.4 1.08.73 1.68.97l.36 2.54c.04.24.25.42.5.42h3.84c.25 0 .46-.18.5-.42l.36-2.54c.6-.24 1.17-.57 1.68-.97l2.39.96c.22.09.47 0 .6-.22l1.92-3.32a.5.5 0 0 0-.12-.64l-2.03-1.58Z"/></svg>
    </RouterLink>
  </header>
</template>

<style scoped>
.top {
  position: sticky; top: 0; z-index: 10; display: flex; align-items: center; gap: 12px;
  padding: 10px 16px; padding-top: max(10px, env(safe-area-inset-top));
  background: color-mix(in srgb, var(--bg) 88%, transparent);
  backdrop-filter: saturate(1.4) blur(12px); -webkit-backdrop-filter: saturate(1.4) blur(12px);
  border-bottom: 1px solid var(--line);
}
.brand { display: flex; align-items: center; gap: 8px; text-decoration: none; color: var(--text);
  font-family: var(--font-display); font-weight: 700; font-size: 20px; }
.tabs { display: flex; gap: 4px; margin: 0 auto; background: var(--surface-2); padding: 3px; border-radius: 999px; }
.tab { padding: 6px 14px; border-radius: 999px; font-weight: 600; color: var(--muted); text-decoration: none; }
@media (max-width: 420px) { .tab { padding: 6px 10px; font-size: 14px; } .top { gap: 6px; } }
.tab.active { background: var(--surface); color: var(--text); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.12); }
.settings { color: var(--muted); }
.settings.active, .settings:hover { color: var(--text); }
@media (max-width: 520px) { .brand span { display: none; } }
</style>
