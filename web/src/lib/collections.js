// Icons for the media types (Apple's Photos calls them Media Types): 24px line drawings, as
// [tag, attributes] lists that CollectionIcon.vue renders (no raw HTML).
const r = (x, y, width, height, rx, extra = {}) => ["rect", { x, y, width, height, rx, ...extra }];
const c = (cx, cy, rr, extra = {}) => ["circle", { cx, cy, r: rr, ...extra }];
const p = (d, extra = {}) => ["path", { d, ...extra }];

export const COLLECTION_ICONS = {
  videos: [r(3, 6, 13, 12, 2), p("m16 10 5-3v10l-5-3")],
  selfies: [c(12, 9.5, 3.2), p("M6.5 18.5a5.5 5.5 0 0 1 11 0"), r(3, 3, 18, 18, 4)],
  live: [c(12, 12, 2.4), c(12, 12, 5.6), c(12, 12, 9, { "stroke-dasharray": "1.6 2.2" })],
  portrait: [p("M12 3a9 9 0 1 0 0 18"), p("M12 3v18", { "stroke-dasharray": "1.5 2" }), p("M12 7.5a4.5 4.5 0 0 1 0 9")],
  panoramas: [p("M2.5 7c6.3 2 12.7 2 19 0v10c-6.3-2-12.7-2-19 0Z")],
  timelapse: [c(12, 12, 9, { "stroke-dasharray": "2 2.4" }), p("M12 7v5l3 2")],
  slomo: [c(12, 12, 9, { "stroke-dasharray": "0.5 2.6", "stroke-width": 2.4 }), p("M12 6v6")],
  bursts: [r(7, 7, 13, 13, 2), p("M4 16V5a1 1 0 0 1 1-1h11")],
  screenshots: [r(6, 2.5, 12, 19, 2.5), p("M3 8V5h3M21 16v3h-3")],
  raw: [r(3, 5, 18, 14, 2), p("M7 15V9h2.2a1.6 1.6 0 0 1 0 3.2H7m2.4 0 1.4 2.8M13 15l1.4-6 1.4 6m-2.3-2h1.8")],
};
