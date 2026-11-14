import { describe, expect, it, vi } from "vitest";
import { mount } from "@vue/test-utils";
import PhotoGrid from "@/components/photos/PhotoGrid.vue";
import { api } from "@/lib/api.js";
import { cropPosition, gridLayout, ratio } from "@/lib/layout.js";

const observers = []; // [{ callback, options }]: so a test can report what the browser would
globalThis.IntersectionObserver = vi.fn(function (callback, options) {
  observers.push({ callback, options });
  this.observe = vi.fn();
  this.unobserve = vi.fn();
  this.disconnect = vi.fn();
});

const items = [
  { id: "a", taken_at: "2025-10-28T05:00:00Z", type: "photo", people: ["Mia"], thumb_url: "a.jpg" },
  { id: "b", taken_at: "2025-09-02T05:00:00Z", type: "video", duration: 75, people: [], thumb_url: "b.jpg" },
];

describe("PhotoGrid", () => {
  it("shows month headings, video badges, and opens the right photo", async () => {
    const w = mount(PhotoGrid, { props: { items, groupBy: "month" } });
    expect(w.findAll("h3").length).toBe(2);
    expect(w.find(".badge").text()).toContain("1:15");
    await w.findAll(".tile")[1].trigger("click");
    expect(w.emitted("open")).toEqual([[1]]);
  });
});

describe("selecting several photos", () => {
  const fresh = () => [
    { id: "a", taken_at: "2025-10-28T05:00:00Z", type: "photo", people: [], thumb_url: "a.jpg", fav: false },
    { id: "b", taken_at: "2025-10-20T05:00:00Z", type: "photo", people: [], thumb_url: "b.jpg", fav: false },
    { id: "c", taken_at: "2025-10-10T05:00:00Z", type: "photo", people: [], thumb_url: "c.jpg", fav: false },
  ];

  it("selects with taps and shift-click ranges, favourites them, and cancels with Esc", async () => {
    const list = fresh();
    const fav = vi.spyOn(api, "favoriteMany").mockResolvedValue({ ok: true });
    const w = mount(PhotoGrid, { props: { items: list }, attachTo: document.body });
    await w.findAll(".tools button").find((b) => b.text() === "Select").trigger("click");
    const tiles = w.findAll(".tile");
    await tiles[0].trigger("click");
    expect(w.emitted("open")).toBeUndefined(); // selecting, not opening
    await tiles[2].trigger("click", { shiftKey: true });
    expect(w.findAll(".cell.on").length).toBe(3);
    const bar = document.body.querySelector(".selbar");
    expect(bar.textContent).toContain("3 selected");
    bar.querySelector(".act").click(); // Favourite
    await new Promise((r) => setTimeout(r));
    expect(fav).toHaveBeenCalledWith(["a", "b", "c"], true);
    expect(list.every((it) => it.fav)).toBe(true);
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await w.vm.$nextTick();
    expect(document.body.querySelector(".selbar")).toBeNull();
    w.unmount();
  });

  it("removes from an album and tells the page", async () => {
    vi.spyOn(api, "removeManyFromAlbum").mockResolvedValue({ removed: 1 });
    const w = mount(PhotoGrid, { props: { items: fresh(), albumId: "abc123abc123" }, attachTo: document.body });
    await w.findAll(".tools button").find((b) => b.text() === "Select").trigger("click");
    await w.findAll(".tile")[1].trigger("click");
    const remove = [...document.body.querySelectorAll(".act")].find((b) => b.textContent.includes("Remove"));
    remove.click();
    await new Promise((r) => setTimeout(r));
    expect(w.emitted("removed")).toEqual([[["b"]]]);
    w.unmount();
  });

  it("can't select on a shared album", () => {
    const w = mount(PhotoGrid, { props: { items: fresh(), selectable: false } });
    expect(w.findAll(".tools button").some((b) => b.text() === "Select")).toBe(false);
    expect(w.find(".check").exists()).toBe(false);
  });
});

describe("layout", () => {
  it("shows whole photos by default and switches to squares", async () => {
    const w = mount(PhotoGrid, { props: { items: [{ ...items[0], w: 4032, h: 3024 }] } });
    expect(w.find(".grid").classes()).toContain("whole");
    expect(w.find(".cell").attributes("style")).toContain("--r: 1.333");
    await w.findAll(".seg button")[1].trigger("click");
    expect(gridLayout.value).toBe("squares");
    expect(w.find(".grid").classes()).toContain("squares");
    gridLayout.value = "whole";
  });

  it("crops squares around the people", () => {
    expect(cropPosition({ w: 400, h: 300 })).toBe("50% 50%");                 // landscape, no faces: centre
    expect(cropPosition({ w: 400, h: 300, focus: [0.1, 0.5] })).toBe("0% 50%");  // face on the left edge
    expect(cropPosition({ w: 400, h: 300, focus: [0.8, 0.5] })).toBe("100% 50%");
    expect(cropPosition({ w: 300, h: 400, focus: [0.5, 0.2] })).toBe("50% 0%");  // portrait, face near the top
    expect(cropPosition({ w: 300, h: 400 })).toBe("50% 10%");                  // portrait, no faces: lean up
    expect(cropPosition({ w: 300, h: 300, focus: [0.9, 0.9] })).toBe("50% 50%"); // already square
    expect(ratio({ w: 6000, h: 1000 })).toBe(2.4);                             // panoramas are capped
  });
});

describe("loading more", () => {
  const moreObserver = () => observers.findLast((o) => o.options?.rootMargin === "800px");
  const report = (...states) => moreObserver().callback(states.map((isIntersecting) => ({ isIntersecting })));

  it("asks for the next page when the end comes near, judging by the latest report", async () => {
    const w = mount(PhotoGrid, { props: { items, hasMore: true }, attachTo: document.body });
    report(false, true); // a fast scroll: left, then came back, in one batch
    expect(w.emitted("more")).toHaveLength(1);
    w.unmount();
  });

  it("asks again when a page arrives and the end is still near, and stops at the last page", async () => {
    const w = mount(PhotoGrid, { props: { items, hasMore: true, loading: true }, attachTo: document.body });
    report(true); // came near while a page was loading: nothing to do yet
    expect(w.emitted("more")).toBeUndefined();
    await w.setProps({ loading: false, items: [...items, { ...items[0], id: "c" }] });
    await new Promise((r) => setTimeout(r));
    expect(w.emitted("more")).toHaveLength(1); // the end is still on screen (jsdom: everything is at the top)
    await w.setProps({ hasMore: false, items: [...items] });
    await new Promise((r) => setTimeout(r));
    expect(w.emitted("more")).toHaveLength(1);
    w.unmount();
  });
});
