import { describe, expect, it, vi } from "vitest";
import { mount } from "@vue/test-utils";
import PhotoGrid from "../src/components/PhotoGrid.vue";

globalThis.IntersectionObserver = vi.fn(function () {
  this.observe = vi.fn();
  this.disconnect = vi.fn();
});

const items = [
  { id: "a", taken_at: "2025-10-28T05:00:00Z", type: "photo", people: ["Aarav"], thumb_url: "a.jpg" },
  { id: "b", taken_at: "2025-09-02T05:00:00Z", type: "video", duration: 75, people: [], thumb_url: "b.jpg" },
];

describe("PhotoGrid", () => {
  it("shows month headings, video badges, and opens the right photo", async () => {
    const w = mount(PhotoGrid, { props: { items, byMonth: true } });
    expect(w.findAll("h3").length).toBe(2);
    expect(w.find(".badge").text()).toContain("1:15");
    await w.findAll(".tile")[1].trigger("click");
    expect(w.emitted("open")).toEqual([[1]]);
  });
});
