// Keyboard shortcuts while a component is on screen: useKeyboard({ Escape: close, f: fav }, { enabled }).
// A handler that returns false lets the key through; afterAny runs after any handled key.
import { onBeforeUnmount, onMounted } from "vue";

export function useKeyboard(keys, { enabled = () => true, afterAny = () => {} } = {}) {
  function onKey(e) {
    if (!enabled() || e.target.closest?.("input, textarea, select, [contenteditable]")) return;
    const handler = keys[e.key];
    if (!handler || handler(e) === false) return;
    afterAny();
  }
  onMounted(() => document.addEventListener("keydown", onKey));
  onBeforeUnmount(() => document.removeEventListener("keydown", onKey));
}
