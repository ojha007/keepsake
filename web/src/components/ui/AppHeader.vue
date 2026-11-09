<script setup>
import { RouterLink } from "vue-router";
import Icon from "@/components/ui/Icon.vue";

const TABS = [
  { to: "/", label: "Photos", names: ["photos"], icon: "photos" },
  { to: "/people", label: "People", names: ["people"], icon: "people" },
  { to: "/albums", label: "Albums", names: ["albums", "album"], icon: "albums" },
  { to: "/map", label: "Map", names: ["map"], icon: "map" },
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
      <Icon name="settings" :size="22" />
    </RouterLink>
  </header>
  <!-- phones: the same tabs as a bottom bar. Outside <header> on purpose: its backdrop blur would make
       position: fixed relative to the header instead of the screen. -->
  <nav class="tabs bottom" aria-label="Main">
    <RouterLink v-for="t in TABS" :key="t.to" :to="t.to" class="tab" :class="{ active: t.names.includes($route.name) }"
      :aria-current="t.names.includes($route.name) ? 'page' : undefined">
      <Icon :name="t.icon" :size="22" class="ico" />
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
