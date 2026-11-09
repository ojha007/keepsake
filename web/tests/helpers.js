import { mount } from "@vue/test-utils";
import { defineComponent, h } from "vue";

/** Run a composable inside a component (for lifecycle hooks); returns [result, wrapper]. */
export function withSetup(fn) {
  let result;
  const wrapper = mount(defineComponent({ setup() { result = fn(); return () => h("div"); } }));
  return [result, wrapper];
}

export const tick = () => new Promise((r) => setTimeout(r, 0));
