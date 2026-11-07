// Open/close the photo viewer through the URL (?photo=<id>), so the phone's Back button closes it
// and a link to a photo can be shared within the family.
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";

export function useViewer(items) {
  const route = useRoute();
  const router = useRouter();
  let pushed = false;

  const index = computed(() => {
    const id = route.query.photo;
    return id ? items.value.findIndex((it) => it.id === id) : -1;
  });
  const openId = computed(() => route.query.photo || null);

  function open(i) {
    pushed = true;
    router.push({ query: { ...route.query, photo: items.value[i].id } });
  }
  function go(i) {
    if (i < 0 || i >= items.value.length) return;
    router.replace({ query: { ...route.query, photo: items.value[i].id } });
  }
  function close() {
    if (pushed) {
      pushed = false;
      router.back();
    } else {
      const { photo, ...rest } = route.query; // eslint-disable-line no-unused-vars
      router.replace({ query: rest });
    }
  }
  return { index, openId, open, go, close };
}
