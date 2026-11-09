// A list of photos that loads a page at a time (timeline, albums, media types, Hidden, a person's photos...).
//
//   const list = usePagedItems((cursor) => api.album(id, cursor), { onPage: (page) => { album.value = page.album } })
//   list.load()      first page (again)       list.more()   the next page, if there is one
//   list.items / list.loading / list.hasMore / list.loaded
//
// Only the latest request counts: if the list is reloaded while a page is loading, the older answer is ignored.
import { computed, ref } from "vue";
import { toastError } from "@/lib/session.js";

export function usePagedItems(fetchPage, { onPage = () => {}, onError = toastError } = {}) {
  const items = ref([]);
  const next = ref(null);
  const loading = ref(false);
  const loaded = ref(false); // the first page has arrived (or failed)
  let latest = 0;

  async function load(reset = true) {
    if (loading.value && !reset) return;
    const id = ++latest;
    loading.value = true;
    try {
      const page = await fetchPage(reset ? undefined : next.value);
      if (id !== latest) return;
      items.value = reset ? page.items : [...items.value, ...page.items];
      next.value = page.next || null;
      onPage(page, reset);
    } catch (err) {
      if (id === latest) onError(err);
    } finally {
      if (id === latest) {
        loading.value = false;
        loaded.value = true;
      }
    }
  }
  const more = () => (next.value ? load(false) : undefined);
  return { items, next, loading, loaded, hasMore: computed(() => Boolean(next.value)), load, more };
}
