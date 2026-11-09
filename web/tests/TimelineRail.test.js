import { describe, expect, it, vi } from "vitest";
import { mount } from "@vue/test-utils";
import TimelineRail from "@/components/photos/TimelineRail.vue";

globalThis.ResizeObserver = vi.fn(function () {
  this.observe = vi.fn();
  this.disconnect = vi.fn();
});

const months = [["2025-10", 50], ["2025-09", 50], ["2019-04", 80], ["2019-03", 20], ["2014-06", 100]];

describe("TimelineRail", () => {
  it("labels each year once, spaced by how many photos it has, and jumps when a year is tapped", async () => {
    const w = mount(TimelineRail, { props: { months, current: "2019-04" } });
    const years = w.findAll(".year");
    expect(years.map((y) => y.text())).toEqual(["2025", "2019", "2014"]);
    expect(years.map((y) => y.attributes("style"))).toEqual(["top: 0%;", "top: 33.33333333333333%;", "top: 66.66666666666666%;"]);
    expect(w.find(".marker").attributes("style")).toBe("top: 33.33333333333333%;");
    await years[2].trigger("click");
    expect(w.emitted("jump")).toEqual([["2014-06"]]);
  });
});
