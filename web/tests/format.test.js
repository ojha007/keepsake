import { describe, expect, it } from "vitest";
import { formatBytes, formatDuration, groupByMonth, groupItems, plural } from "@/lib/format.js";
import { toMonthsByYear, toYears } from "@/lib/periods.js";

describe("format", () => {
  it("formats durations and sizes", () => {
    expect(formatDuration(75.4)).toBe("1:15");
    expect(formatDuration(null)).toBe("");
    expect(formatBytes(2_400_000)).toBe("2.4 MB");
    expect(formatBytes(1_500_000_000)).toBe("1.5 GB");
    expect(formatBytes(300)).toBe("1 KB");
    expect(plural(1, "photo")).toBe("1 photo");
    expect(plural(3, "photo")).toBe("3 photos");
  });

  it("groups items by month and keeps their positions", () => {
    const items = [
      { id: "a", taken_at: "2025-10-28T05:00:00Z" },
      { id: "b", taken_at: "2025-10-02T05:00:00Z" },
      { id: "c", taken_at: "2025-09-15T05:00:00Z" },
    ];
    const groups = groupByMonth(items);
    expect(groups.map((g) => g.key)).toEqual(["2025-10", "2025-09"]);
    expect(groups[1].entries).toEqual([{ item: items[2], index: 2 }]);
  });
});

describe("grouping by day, years and months", () => {
  it("groups by local day and keeps each day's month for the year rail", () => {
    const items = [
      { id: "a", taken_at: "2024-10-12T09:00:00" },
      { id: "b", taken_at: "2024-10-12T08:00:00" },
      { id: "c", taken_at: "2024-10-11T20:00:00" },
    ];
    const days = groupItems(items, "day");
    expect(days.map((d) => [d.key, d.month, d.entries.length])).toEqual([["2024-10-12", "2024-10", 2], ["2024-10-11", "2024-10", 1]]);
    expect(days[0].label).toMatch(/2024/);
    expect(groupItems(items).length).toBe(1);
    expect(days[1].entries[0].index).toBe(2); // indexes into the whole list (for the viewer)
  });

  it("adds months up into years, with the busiest month's cover", () => {
    const months = [["2024-10", 5], ["2024-02", 20], ["2023-12", 3]];
    const covers = { "2024-10": { id: "x" }, "2024-02": { id: "y" } };
    expect(toYears(months, covers)).toEqual([
      { key: "2024", label: "2024", count: 25, cover: { id: "y" } },
      { key: "2023", label: "2023", count: 3, cover: null },
    ]);
    const byYear = toMonthsByYear(months, covers);
    expect(byYear.map((y) => [y.year, y.months.map((m) => m.key)])).toEqual([["2024", ["2024-10", "2024-02"]], ["2023", ["2023-12"]]]);
    expect(byYear[0].months[0]).toMatchObject({ count: 5, cover: { id: "x" } });
    expect(byYear[0].months[0].label.length).toBeGreaterThan(2);
  });
});
