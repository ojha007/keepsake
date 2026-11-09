// A photo's full details (people, files, video link, place), fetched once and cached for the viewer's lifetime.
import { ref } from "vue";
import { api } from "@/lib/api.js";
import { toastError } from "@/lib/session.js";

export function usePhotoDetail(item) {
  const detail = ref(null);
  const cache = new Map();

  function fetch(it) {
    if (!cache.has(it.id)) cache.set(it.id, api.item(it.id).catch((err) => { cache.delete(it.id); throw err; }));
    return cache.get(it.id);
  }
  async function load() {
    const it = item.value;
    detail.value = null;
    if (!it) return;
    try {
      const d = await fetch(it);
      if (item.value?.id === it.id) detail.value = d; // still on the same photo
    } catch (err) {
      toastError(err);
    }
  }
  const forget = (id) => cache.delete(id);
  async function reload() {
    if (item.value) forget(item.value.id);
    await load();
  }
  return { detail, load, reload, forget };
}
