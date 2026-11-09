// The viewer's details: a side panel on wide screens (remembered on this device), a bottom sheet on phones
// (always starts closed, or it would cover every photo you open).
import { ref, watch } from "vue";
import { storage } from "@/lib/storage.js";

const KEY = "keepsake.viewer.info";

export function useDetailsPanel(wide) {
  const open = ref(wide.value && storage.get(KEY) !== "0");
  watch(open, (v) => { if (wide.value) storage.set(KEY, v ? "1" : "0"); });
  const isSheet = () => open.value && !wide.value;
  return { open, isSheet, toggle: () => { open.value = !open.value; }, close: () => { open.value = false; } };
}
