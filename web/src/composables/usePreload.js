// Fetch the next and previous photos' previews ahead of time, so moving between photos never waits.
const AHEAD = [1, -1, 2, 3];

export function usePreload(items, index) {
  const done = new Set();
  return function preload() {
    for (const d of AHEAD) {
      const url = items.value[index.value + d]?.preview_url;
      if (url && !done.has(url)) {
        done.add(url);
        const img = new Image();
        img.decoding = "async";
        img.src = url;
      }
    }
  };
}
