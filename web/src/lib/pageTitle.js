// The browser tab's title (and what screen readers announce on a new page): "Japan 2023 · Keepsake".
// Each route has a title (router.js); pages about one thing (an album, a person, a search) name it with setTitle.
import { watchEffect } from "vue";

const APP = "Keepsake";

export function titleFor(...parts) {
  return [...parts.filter(Boolean), APP].join(" · ");
}

/** Keep the tab's title in step with what the page shows: usePageTitle(() => album.value?.name). */
export function usePageTitle(part) {
  watchEffect(() => {
    const p = part();
    if (p) document.title = titleFor(p);
  });
}
