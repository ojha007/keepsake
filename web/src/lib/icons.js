// Every icon in the app, in one place. Each is a list of [tag, attributes] drawn by components/ui/Icon.vue
// (24×24 line drawings unless it says otherwise), so icons look the same everywhere and templates stay short.
const r = (x, y, width, height, rx, extra = {}) => ["rect", { x, y, width, height, rx, ...extra }];
const c = (cx, cy, rr, extra = {}) => ["circle", { cx, cy, r: rr, ...extra }];
const p = (d, extra = {}) => ["path", { d, ...extra }];

export const ICONS = {
  // actions
  close: { parts: [p("M6 6l12 12M18 6L6 18")], width: 2.2 },
  heart: { parts: [p("M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z")] },
  "album-add": { parts: [r(3, 5, 14, 14, 2.5), p("M20 8v12a1 1 0 0 1-1 1H7"), p("M10 9v6M7 12h6")] },
  hide: { parts: [p("M3 3l18 18M10.6 5.1A10 10 0 0 1 12 5c5 0 9 4.5 10 7a13 13 0 0 1-3 4M6.6 6.6C4.2 8 2.6 10.3 2 12c1 2.5 5 7 10 7a9.8 9.8 0 0 0 4.4-1M9.9 9.9a3 3 0 0 0 4.2 4.2")] },
  show: { parts: [p("M2 12c1-2.5 5-7 10-7s9 4.5 10 7c-1 2.5-5 7-10 7S3 14.5 2 12z"), c(12, 12, 3)] },
  recover: { parts: [p("M4 12a8 8 0 1 0 2.3-5.7L4 8.6"), p("M4 4v4.6h4.6")] },
  trash: { parts: [p("M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3")] },
  erase: { parts: [p("M4 7h16M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3M10 11l4 6M14 11l-4 6")] },
  info: { parts: [c(12, 12, 9), p("M12 11v6M12 7.5v.5", { "stroke-width": 2.4 })] },
  prev: { parts: [p("M15 5l-7 7 7 7")], width: 2.4 },
  next: { parts: [p("M9 5l7 7-7 7")], width: 2.4 },
  check: { parts: [p("M5 12.5l4.2 4.2L19 7")], width: 3 },
  more: { fill: true, parts: [c(5, 12, 2), c(12, 12, 2), c(19, 12, 2)] },
  share: { parts: [p("M12 3v12M7.5 7.5 12 3l4.5 4.5"), p("M8 10H6a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7a2 2 0 0 0-2-2h-2")] },
  play: { fill: true, parts: [p("M8 5.5v13a1 1 0 0 0 1.5.86l10.5-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5Z")] },
  pause: { fill: true, parts: [r(6, 5, 4, 14, 1), r(14, 5, 4, 14, 1)] },
  download: { parts: [p("M12 4v11M7.5 10.5 12 15l4.5-4.5M5 20h14")] },
  clock: { parts: [c(12, 12, 9), p("M12 7v5l3 2")] },
  person: { parts: [c(12, 8.5, 3.8), p("M4.5 20c.8-3.8 3.9-6 7.5-6s6.7 2.2 7.5 6")] },
  calendar: { parts: [r(3.5, 5, 17, 15.5, 2.5), p("M3.5 10h17M8 3v4M16 3v4")] },
  search: { fill: true, parts: [p("M10.5 3a7.5 7.5 0 0 1 5.9 12.1l4.7 4.7-1.4 1.4-4.7-4.7A7.5 7.5 0 1 1 10.5 3Zm0 2a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11Z")] },
  settings: { fill: true, parts: [p("M12 15.5a3.5 3.5 0 1 1 0-7 3.5 3.5 0 0 1 0 7Zm7.43-2.53a7.8 7.8 0 0 0 0-1.94l2.03-1.58a.5.5 0 0 0 .12-.64l-1.92-3.32a.5.5 0 0 0-.6-.22l-2.39.96a7.3 7.3 0 0 0-1.68-.97l-.36-2.54A.5.5 0 0 0 14.13 2h-3.84a.5.5 0 0 0-.5.42l-.36 2.54c-.6.24-1.17.57-1.68.97l-2.39-.96a.5.5 0 0 0-.6.22L2.84 8.51a.5.5 0 0 0 .12.64l2.03 1.58a7.8 7.8 0 0 0 0 1.94L2.96 14.25a.5.5 0 0 0-.12.64l1.92 3.32c.13.22.39.31.6.22l2.39-.96c.51.4 1.08.73 1.68.97l.36 2.54c.04.24.25.42.5.42h3.84c.25 0 .46-.18.5-.42l.36-2.54c.6-.24 1.17-.57 1.68-.97l2.39.96c.22.09.47 0 .6-.22l1.92-3.32a.5.5 0 0 0-.12-.64l-2.03-1.58Z")] },

  // main tabs
  photos: { parts: [p("M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v11a2.5 2.5 0 0 1-2.5 2.5h-11A2.5 2.5 0 0 1 4 17.5zM4 15l4.5-4.5 4 4 2.5-2.5L20 17M15.5 8.5h.01")], width: 1.9 },
  people: { parts: [p("M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM3 20c.6-3.4 3.1-5.5 6-5.5s5.4 2.1 6 5.5M16 4.5a3.3 3.3 0 0 1 0 6.3M18 14.6c1.6.8 2.7 2.6 3 5.4")], width: 1.9 },
  albums: { parts: [p("M4 8.5A2.5 2.5 0 0 1 6.5 6H17a2.5 2.5 0 0 1 2.5 2.5v9A2.5 2.5 0 0 1 17 20H6.5A2.5 2.5 0 0 1 4 17.5zM7 3h11.5A2.5 2.5 0 0 1 21 5.5V15")], width: 1.9 },
  plane: { parts: [p("M10.5 13.5 3 11l1-1.5 7.5.5L16 4.5a1.8 1.8 0 0 1 2.5 2.5L13 11.5l.5 7.5L12 20l-2.5-7.5L6 16l.5 2.5-1 1-1.5-3-3-1.5 1-1 2.5.5z")], width: 1.6 },
  map: { parts: [p("M12 21s-6.5-5.7-6.5-11.3a6.5 6.5 0 0 1 13 0C18.5 15.3 12 21 12 21zM12 12.3a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z")], width: 1.9 },

  // grid layouts (filled, 20×20)
  "layout-whole": { fill: true, box: 20, parts: [r(2, 3, 9, 6, 1), r(12, 3, 6, 6, 1), r(2, 11, 5, 6, 1), r(8, 11, 10, 6, 1)] },
  "layout-squares": { fill: true, box: 20, parts: [r(2, 2, 7, 7, 1), r(11, 2, 7, 7, 1), r(2, 11, 7, 7, 1), r(11, 11, 7, 7, 1)] },
  "layout-list": { fill: true, box: 20, parts: [r(2, 3, 5, 4, 1), r(9, 4, 9, 2, 1), r(2, 8.5, 5, 4, 1), r(9, 9.5, 9, 2, 1), r(2, 14, 5, 4, 1), r(9, 15, 9, 2, 1)] },

  // media types (Albums → Media types)
  "media-videos": { parts: [r(3, 6, 13, 12, 2), p("m16 10 5-3v10l-5-3")], width: 1.7 },
  "media-selfies": { parts: [c(12, 9.5, 3.2), p("M6.5 18.5a5.5 5.5 0 0 1 11 0"), r(3, 3, 18, 18, 4)], width: 1.7 },
  "media-live": { parts: [c(12, 12, 2.4), c(12, 12, 5.6), c(12, 12, 9, { "stroke-dasharray": "1.6 2.2" })], width: 1.7 },
  "media-portrait": { parts: [p("M12 3a9 9 0 1 0 0 18"), p("M12 3v18", { "stroke-dasharray": "1.5 2" }), p("M12 7.5a4.5 4.5 0 0 1 0 9")], width: 1.7 },
  "media-panoramas": { parts: [p("M2.5 7c6.3 2 12.7 2 19 0v10c-6.3-2-12.7-2-19 0Z")], width: 1.7 },
  "media-timelapse": { parts: [c(12, 12, 9, { "stroke-dasharray": "2 2.4" }), p("M12 7v5l3 2")], width: 1.7 },
  "media-slomo": { parts: [c(12, 12, 9, { "stroke-dasharray": "0.5 2.6", "stroke-width": 2.4 }), p("M12 6v6")], width: 1.7 },
  "media-bursts": { parts: [r(7, 7, 13, 13, 2), p("M4 16V5a1 1 0 0 1 1-1h11")], width: 1.7 },
  "media-screenshots": { parts: [r(6, 2.5, 12, 19, 2.5), p("M3 8V5h3M21 16v3h-3")], width: 1.7 },
  "media-raw": { parts: [r(3, 5, 18, 14, 2), p("M7 15V9h2.2a1.6 1.6 0 0 1 0 3.2H7m2.4 0 1.4 2.8M13 15l1.4-6 1.4 6m-2.3-2h1.8")], width: 1.7 },
};
