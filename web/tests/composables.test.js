import { describe, expect, it, vi } from "vitest";
import { mount } from "@vue/test-utils";
import { computed, ref } from "vue";
import Icon from "@/components/ui/Icon.vue";
import { useCarousel } from "@/composables/useCarousel.js";
import { useDetailsPanel } from "@/composables/useDetailsPanel.js";
import { useDragToClose } from "@/composables/useDragToClose.js";
import { useKeyboard } from "@/composables/useKeyboard.js";
import { usePagedItems } from "@/composables/usePagedItems.js";
import { ICONS } from "@/lib/icons.js";
import { tick, withSetup } from "./helpers.js";

describe("usePagedItems", () => {
  it("loads, appends the next page, and stops at the end", async () => {
    const pages = { undefined: { items: [1, 2], next: "c2" }, c2: { items: [3], next: null } };
    const onPage = vi.fn();
    const list = usePagedItems((cursor) => Promise.resolve(pages[cursor]), { onPage });
    await list.load();
    expect(list.items.value).toEqual([1, 2]);
    expect(list.hasMore.value).toBe(true);
    await list.more();
    expect(list.items.value).toEqual([1, 2, 3]);
    expect(list.hasMore.value).toBe(false);
    expect(list.more()).toBeUndefined(); // nothing left
    expect(onPage).toHaveBeenCalledTimes(2);
    expect(list.loaded.value).toBe(true);
  });

  it("ignores an older answer that arrives after a reload", async () => {
    let resolveSlow;
    const fetch = vi.fn()
      .mockReturnValueOnce(new Promise((r) => { resolveSlow = r; }))
      .mockResolvedValueOnce({ items: ["new"], next: null });
    const list = usePagedItems(fetch);
    const first = list.load();
    await list.load(); // e.g. the search changed
    resolveSlow({ items: ["stale"], next: null });
    await first;
    expect(list.items.value).toEqual(["new"]);
    expect(list.loading.value).toBe(false);
  });

  it("reports errors", async () => {
    const onError = vi.fn();
    const list = usePagedItems(() => Promise.reject(new Error("offline")), { onError });
    await list.load();
    expect(onError).toHaveBeenCalledWith(expect.objectContaining({ message: "offline" }));
    expect(list.loading.value).toBe(false);
  });
});

describe("useCarousel", () => {
  function setup(extra = {}) {
    const stage = ref({ clientWidth: 400, getBoundingClientRect: () => ({ left: 0, top: 0, width: 400, height: 800 }) });
    const index = ref(1);
    const calls = { go: [], close: 0, taps: 0, swipes: [] };
    const c = useCarousel({
      stage, index, count: computed(() => 3),
      onGo: (i) => calls.go.push(i), onClose: () => { calls.close++; }, onTap: () => { calls.taps++; },
      onSwipe: (dir) => { calls.swipes.push(dir); return extra.handleSwipe ?? false; }, ...extra,
    });
    const target = { closest: () => null };
    const drag = (dx, dy, { ms = 300, type = "touch" } = {}) => {
      c.handlers.pointerdown({ button: 0, target, clientX: 200, clientY: 400, timeStamp: 0, pointerType: type, pointerId: 1 });
      c.handlers.pointermove({ clientX: 200 + dx / 2, clientY: 400 + dy / 2, timeStamp: ms / 2, pointerType: type });
      c.handlers.pointermove({ clientX: 200 + dx, clientY: 400 + dy, timeStamp: ms, pointerType: type });
      c.handlers.pointerup({ clientX: 200 + dx, clientY: 400 + dy, timeStamp: ms, pointerType: type });
    };
    return { c, calls, drag, index };
  }

  it("a swipe moves exactly one photo, and nothing else can slide until it lands", () => {
    vi.useFakeTimers();
    const { c, calls, drag } = setup();
    drag(-150, 0);
    expect(c.track.sliding).toBe(true);
    drag(-150, 0); // a second quick swipe while sliding
    c.slide(1);
    vi.advanceTimersByTime(300);
    expect(calls.go).toEqual([2]);
    vi.useRealTimers();
  });

  it("a small drag snaps back; a quick flick is enough", () => {
    vi.useFakeTimers();
    const { c, calls, drag } = setup();
    drag(-20, 0);
    expect(c.track.sliding).toBe(false);
    drag(-40, 0, { ms: 60 }); // fast
    vi.advanceTimersByTime(300);
    expect(calls.go).toEqual([2]);
    vi.useRealTimers();
  });

  it("can't slide past the ends", () => {
    const { c, calls, index } = setup();
    index.value = 2;
    c.slide(1);
    expect(c.track.sliding).toBe(false);
    expect(calls.go).toEqual([]);
  });

  it("swipe down closes; vertical swipes go to onSwipe first", () => {
    const { calls, drag } = setup();
    drag(0, 200);
    expect(calls.swipes).toEqual(["down"]);
    expect(calls.close).toBe(1);
    drag(0, -200);
    expect(calls.swipes).toEqual(["down", "up"]);
  });

  it("a handled swipe (the details sheet) doesn't close the viewer", () => {
    const { calls, drag } = setup({ handleSwipe: true });
    drag(0, 200);
    expect(calls.close).toBe(0);
  });

  it("taps: one is a tap, two zoom in, and zoomed drags pan", () => {
    vi.useFakeTimers();
    const { c, calls, drag } = setup();
    drag(0, 0);
    vi.advanceTimersByTime(300);
    expect(calls.taps).toBe(1);
    drag(0, 0);
    drag(0, 0);
    expect(c.zoom.scale).toBe(2.5);
    drag(30, 0);
    expect(c.zoom.x).not.toBe(0);
    expect(c.track.x).toBe(0);
    c.photoChanged();
    expect(c.zoom.scale).toBe(1);
    vi.useRealTimers();
  });
});

describe("useDetailsPanel", () => {
  it("starts closed on a phone even if it was left open on a computer", () => {
    localStorage.setItem("keepsake.viewer.info", "1");
    expect(useDetailsPanel(ref(false)).open.value).toBe(false);
    expect(useDetailsPanel(ref(true)).open.value).toBe(true);
  });

  it("only remembers on wide screens", async () => {
    localStorage.setItem("keepsake.viewer.info", "1");
    const phone = useDetailsPanel(ref(false));
    phone.toggle();
    await tick();
    expect(localStorage.getItem("keepsake.viewer.info")).toBe("1");
    const wide = useDetailsPanel(ref(true));
    wide.close();
    await tick();
    expect(localStorage.getItem("keepsake.viewer.info")).toBe("0");
    expect(phone.isSheet()).toBe(true);
  });
});

describe("useDragToClose", () => {
  const target = { setPointerCapture: () => {} };
  it("closes past the threshold and snaps back otherwise", () => {
    const close = vi.fn();
    const d = useDragToClose(close);
    d.handlers.pointerdown({ clientY: 100, currentTarget: target, pointerId: 1 });
    d.handlers.pointermove({ clientY: 140 });
    expect(d.style.value.transform).toBe("translateY(40px)");
    d.handlers.pointerup();
    expect(close).not.toHaveBeenCalled();
    expect(d.style.value).toBeNull();
    d.handlers.pointerdown({ clientY: 100, currentTarget: target, pointerId: 1 });
    d.handlers.pointermove({ clientY: 60 }); // dragging up doesn't move it
    expect(d.style.value).toBeNull();
    d.handlers.pointermove({ clientY: 200 });
    d.handlers.pointerup();
    expect(close).toHaveBeenCalledOnce();
  });
});

describe("useKeyboard", () => {
  it("runs shortcuts while mounted, skips typing and disabled states", () => {
    const close = vi.fn();
    const after = vi.fn();
    let enabled = true;
    const [, wrapper] = withSetup(() => useKeyboard({ Escape: close, x: () => false }, { enabled: () => enabled, afterAny: after }));
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "x" })); // declined
    expect(close).toHaveBeenCalledOnce();
    expect(after).toHaveBeenCalledOnce();
    enabled = false;
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    wrapper.unmount();
    enabled = true;
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(close).toHaveBeenCalledOnce();
  });
});

describe("Icon", () => {
  it("draws every icon in the set", () => {
    for (const name of Object.keys(ICONS)) {
      const w = mount(Icon, { props: { name } });
      expect(w.find("svg").exists()).toBe(true);
      expect(w.findAll("svg > *").length).toBeGreaterThan(0);
    }
  });

  it("fills a line icon on request, and filled icons have no stroke", () => {
    expect(mount(Icon, { props: { name: "heart", filled: true } }).find("svg").attributes("fill")).toBe("currentColor");
    expect(mount(Icon, { props: { name: "heart" } }).find("svg").attributes("fill")).toBe("none");
    expect(mount(Icon, { props: { name: "search" } }).find("svg").attributes("stroke")).toBe("none");
  });
});
