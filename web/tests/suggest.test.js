import { beforeEach, describe, expect, it } from "vitest";
import { forgetSearches, recentSearches, rememberSearch, suggest } from "@/lib/suggest.js";
import { fileFor } from "@/lib/share.js";
import { searchSummary } from "@/lib/searchSummary.js";
import { daysBetween } from "@/lib/format.js";

const sources = {
  people: [{ name: "Mia", aliases: ["Mimi"] }, { name: "Sam" }, { name: "" }],
  types: [{ id: "selfies", name: "Selfies" }, { id: "videos", name: "Videos" }],
  years: ["2024", "2023", "2019"],
  recent: ["mia at the beach"],
  places: [{ name: "Pokhara", country: false }, { name: "Nepal", country: true }, { name: "Mittagong", country: false }],
};

describe("search suggestions", () => {
  beforeEach(() => forgetSearches());

  it("offers recent searches, people, places and types for an empty box", () => {
    const kinds = suggest("", sources).map((s) => s.kind);
    expect(kinds).toEqual(["recent", "person", "person", "place", "place", "type", "type"]);
  });

  it("completes the word being typed, keeping the earlier words", () => {
    const s = suggest("me and mi", sources);
    expect(s.find((x) => x.kind === "person")).toMatchObject({ label: "Mia", value: "me and Mia" });
  });

  it("matches nicknames and says whose they are", () => {
    expect(suggest("mim", sources)[0]).toMatchObject({ label: "Mimi", hint: "Mia", value: "Mimi" });
  });

  it("suggests years from a few digits and media types by name", () => {
    expect(suggest("selfies 20", sources).filter((x) => x.kind === "year").map((x) => x.value))
      .toEqual(["selfies 2024", "selfies 2023", "selfies 2019"]);
    expect(suggest("vid", sources)[0]).toMatchObject({ kind: "type", value: "videos", icon: "media-videos" });
  });

  it("suggests the places the family has photos from", () => {
    expect(suggest("me in pok", sources)[0]).toMatchObject({ kind: "place", value: "me in Pokhara", icon: "map" });
    expect(suggest("nep", sources)[0]).toMatchObject({ kind: "place", value: "Nepal" });
    expect(suggest("", sources).filter((x) => x.kind === "place").map((x) => x.label)).toEqual(["Pokhara", "Mittagong"]);
  });

  it("doesn't suggest a word that's already typed", () => {
    expect(suggest("Mia m", sources).some((x) => x.label === "Mia")).toBe(false);
  });

  it("remembers recent searches, newest first, without duplicates", () => {
    rememberSearch("beach");
    rememberSearch("Sam");
    rememberSearch("BEACH");
    rememberSearch("  ");
    expect(recentSearches()).toEqual(["BEACH", "Sam"]);
    forgetSearches();
    expect(recentSearches()).toEqual([]);
  });
});

describe("sharing", () => {
  const item = { id: "abcdef123456", taken_at: "2024-05-01T10:00:00Z", type: "photo", preview_url: "/p.jpg" };
  it("shares the preview of a photo and the playable copy of a video", () => {
    expect(fileFor(item, null)).toEqual({ url: "/p.jpg", name: "2024-05-01 123456.jpg" });
    expect(fileFor({ ...item, type: "video" }, { video_url: "/v.mp4" })).toEqual({ url: "/v.mp4", name: "2024-05-01 123456.mp4" });
  });
});

describe("search summary and trips", () => {
  it("says what a search was understood as", () => {
    expect(searchSummary({ people: ["Mia"], place: "Pokhara", text: "", year: 2023 }, 12)).toBe("12 results · Mia · in Pokhara · 2023");
  });
  it("counts a trip's days, first and last included", () => {
    expect(daysBetween("2024-04-02T01:00:00Z", "2024-04-05T23:00:00Z")).toBe(4);
    expect(daysBetween("2024-04-02T01:00:00Z", "2024-04-02T05:00:00Z")).toBe(1);
  });
});
