// Stop the page behind an overlay from scrolling while the overlay is open.
import { onBeforeUnmount, onMounted } from "vue";

export function useScrollLock() {
  onMounted(() => { document.body.style.overflow = "hidden"; });
  onBeforeUnmount(() => { document.body.style.overflow = ""; });
}
