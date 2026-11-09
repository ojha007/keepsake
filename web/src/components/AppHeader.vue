<script setup>
import { RouterLink } from "vue-router";

const TABS = [
  { to: "/", label: "Photos", names: ["photos"], icon: "M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v11a2.5 2.5 0 0 1-2.5 2.5h-11A2.5 2.5 0 0 1 4 17.5zM4 15l4.5-4.5 4 4 2.5-2.5L20 17M15.5 8.5h.01" },
  { to: "/people", label: "People", names: ["people"], icon: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM3 20c.6-3.4 3.1-5.5 6-5.5s5.4 2.1 6 5.5M16 4.5a3.3 3.3 0 0 1 0 6.3M18 14.6c1.6.8 2.7 2.6 3 5.4" },
  { to: "/albums", label: "Albums", names: ["albums", "album"], icon: "M4 8.5A2.5 2.5 0 0 1 6.5 6H17a2.5 2.5 0 0 1 2.5 2.5v9A2.5 2.5 0 0 1 17 20H6.5A2.5 2.5 0 0 1 4 17.5zM7 3h11.5A2.5 2.5 0 0 1 21 5.5V15" },
  { to: "/map", label: "Map", names: ["map"], icon: "M12 21s-6.5-5.7-6.5-11.3a6.5 6.5 0 0 1 13 0C18.5 15.3 12 21 12 21zM12 12.3a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z" },
];
</script>

<template>
  <header class="top">
    <RouterLink to="/" class="brand" aria-label="Keepsake home">
      <img src="/icon.svg" alt="" width="28" height="28" />
      <span>Keepsake</span>
    </RouterLink>
    <nav class="tabs in-bar" aria-label="Main">
      <RouterLink v-for="t in TABS" :key="t.to" :to="t.to" class="tab" :class="{ active: t.names.includes($route.name) }"
        :aria-current="t.names.includes($route.name) ? 'page' : undefined">{{ t.label }}</RouterLink>
    </nav>
    <RouterLink to="/settings" class="icon-btn settings" :class="{ active: $route.name === 'settings' }" aria-label="Settings" title="Settings">
      <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path fill="currentColor" d="M12 15.5a3.5 3.5 0 1 1 0-7 3.5 3.5 0 0 1 0 7Zm7.43-2.53a7.8 7.8 0 0 0 0-1.94l2.03-1.58a.5.5 0 0 0 .12-.64l-1.92-3.32a.5.5 0 0 0-.6-.22l-2.39.96a7.3 7.3 0 0 0-1.68-.97l-.36-2.54A.5.5 0 0 0 14.13 2h-3.84a.5.5 0 0 0-.5.42l-.36 2.54c-.6.24-1.17.57-1.68.97l-2.39-.96a.5.5 0 0 0-.6.22L2.84 8.51a.5.5 0 0 0 .12.64l2.03 1.58a7.8 7.8 0 0 0 0 1.94L2.96 14.25a.5.5 0 0 0-.12.64l1.92 3.32c.13.22.39.31.6.22l2.39-.96c.51.4 1.08.73 1.68.97l.36 2.54c.04.24.25.42.5.42h3.84c.25 0 .46-.18.5-.42l.36-2.54c.6-.24 1.17-.57 1.68-.97l2.39.96c.22.09.47 0 .6-.22l1.92-3.32a.5.5 0 0 0-.12-.64l-2.03-1.58Z"/></svg>
    </RouterLink>
  </header>
  <!-- phones: the same tabs as a bottom bar. Outside <header> on purpose: its backdrop blur would make
       position: fixed relative to the header instead of the screen. -->
  <nav class="tabs bottom" aria-label="Main">
    <RouterLink v-for="t in TABS" :key="t.to" :to="t.to" class="tab" :class="{ active: t.names.includes($route.name) }"
      :aria-current="t.names.includes($route.name) ? 'page' : undefined">
      <svg class="ico" viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path :d="t.icon" fill="none" stroke="currentColor"
        stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" /></svg>
      <span>{{ t.label }}</span>
    </RouterLink>
  </nav>
</template>

<style scoped>
.top {
  position: sticky; top: 0; z-index: 10; display: flex; align-items: center; gap: 12px;
  padding: 10px 16px; padding-top: max(10px, env(safe-area-inset-top));
  background: color-mix(in srgb, var(--bg) 82%, transparent);
  backdrop-filter: saturate(1.6) blur(16px); -webkit-backdrop-filter: saturate(1.6) blur(16px);
  border-bottom: 1px solid color-mix(in srgb, var(--line) 70%, transparent);
}
.brand { display: flex; align-items: center; gap: 8px; text-decoration: none; color: var(--text);
  font-family: var(--font-display); font-weight: 700; font-size: 20px; letter-spacing: -0.01em; }
.in-bar { display: flex; gap: 2px; margin: 0 auto; background: var(--surface-2); padding: 3px; border-radius: 999px; }
.in-bar .tab { padding: 6px 14px; border-radius: 999px; font-weight: 600; color: var(--muted); text-decoration: none; transition: background 0.2s, color 0.2s; }
.in-bar .tab:hover { color: var(--text); }
.in-bar .tab.active { background: var(--surface); color: var(--text); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.12); }
.settings { color: var(--muted); margin-left: auto; }
.settings.active, .settings:hover { color: var(--text); }
.bottom { display: none; }

/* phones: a bottom tab bar, like an app */
@media (max-width: 640px) {
  .in-bar { display: none; }
  .bottom { display: flex; position: fixed; z-index: 30; left: 0; right: 0; bottom: 0; justify-content: space-around;
    padding: 6px 8px max(6px, env(safe-area-inset-bottom)); background: color-mix(in srgb, var(--bg) 86%, transparent);
    backdrop-filter: saturate(1.6) blur(18px); -webkit-backdrop-filter: saturate(1.6) blur(18px);
    border-top: 1px solid color-mix(in srgb, var(--line) 70%, transparent); }
  .bottom .tab { flex: 1; display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 4px 0; font-size: 11px;
    font-weight: 600; color: var(--muted); text-decoration: none; border-radius: 12px; -webkit-tap-highlight-color: transparent; }
  .bottom .tab.active { color: var(--accent); }
  .bottom .ico { transition: transform 0.2s; }
  .bottom .tab.active .ico { transform: translateY(-1px) scale(1.06); }
}
</style>
