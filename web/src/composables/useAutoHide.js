// Controls that fade out while you look and come back when you move: `visible` goes false `ms` after the last
// wake(), unless canHide() says not now (e.g. a dialog is open or the photo is zoomed).
import { onBeforeUnmount, ref } from "vue";

export function useAutoHide(ms = 3000, canHide = () => true) {
  const visible = ref(true);
  let timer = null;
  function wake() {
    visible.value = true;
    clearTimeout(timer);
    timer = setTimeout(() => { if (canHide()) visible.value = false; }, ms);
  }
  const toggle = () => { visible.value = !visible.value; };
  onBeforeUnmount(() => clearTimeout(timer));
  return { visible, wake, toggle };
}
