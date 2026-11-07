import { describe, expect, it } from "vitest";
import { formatBytes, formatDuration, groupByMonth, plural } from "../src/lib/format.js";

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
