// A fake Keepsake API for working on the UI locally (`make dev`): sample photos, people, albums, accounts and
// a running archive, all made up and kept in memory. No AWS, no sign-in. Photos are drawn as SVGs.
// Changes (favourites, albums, names) last until you restart the dev server.

const DAY = 86400;
const now = () => Math.floor(Date.now() / 1000);
const COLORS = ["#5e8c5a", "#4670a8", "#c7963f", "#b54f4f", "#7a5aa0", "#3f9a9a", "#a8743f", "#6b7d3a"];
const SHAPES = [[4, 3], [3, 4], [16, 9], [1, 1], [3, 4], [4, 3], [9, 16], [3, 2]];
const PEOPLE = [
  { id: "a00000000001", name: "Amir", aliases: ["me"], face_count: 140 },
  { id: "a00000000002", name: "Sadichhaya", aliases: [], face_count: 120 },
  { id: "a00000000003", name: "Mia", aliases: ["daughter"], face_count: 95 },
  { id: "a00000000004", name: "", aliases: [], face_count: 12 },
];

// ---------- a library of ~400 photos over 6 years ----------
let seed = 7;
const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
const items = [];
{
  let t = Date.UTC(2026, 9, 30, 9) / 1000;
  for (let i = 0; i < 400; i++) {
    t -= Math.floor(rand() * 6 * DAY) + 3600;
    const [w, h] = SHAPES[i % SHAPES.length];
    const type = i % 9 === 4 ? "video" : i % 5 === 2 ? "live" : "photo";
    const people = PEOPLE.filter((p, k) => p.name && (i + k) % (k + 3) === 0).map((p) => p.name);
    const lat = i % 3 === 0 ? -37.81 + (rand() - 0.5) * 0.3 : i % 7 === 0 ? -33.86 + (rand() - 0.5) * 0.2 : null;
    items.push({
      id: i.toString(16).padStart(20, "0"), account: i % 4 === 0 ? "partner" : "amir", type,
      taken_at: new Date(t * 1000).toISOString().replace(/\.\d+Z$/, "Z"), duration: type === "video" ? 5 + (i % 50) : null,
      people, w: w * 400, h: h * 400, archived: t < now() - 365 * DAY, fav: i % 13 === 0,
      focus: [0.3 + (i % 5) * 0.1, 0.35], gps: lat ? { lat, lon: (i % 7 === 0 ? 151.2 : 144.96) + (rand() - 0.5) * 0.3 } : null,
    });
  }
}
// media types, like the indexer would file them
for (const [i, it] of items.entries()) {
  const c = [];
  if (it.type === "video") c.push("videos");
  if (it.type === "live") c.push("live");
  if (it.type === "photo" && i % 11 === 3) c.push("selfies");
  if (it.type === "photo" && i % 10 === 1) c.push("portrait");
  if (it.type === "photo" && i % 37 === 5) { c.push("panoramas"); it.w = 4800; it.h = 1400; }
  if (it.type === "photo" && i % 17 === 8) { c.push("screenshots"); it.w = 1179; it.h = 2556; }
  if (it.type === "video" && i % 2 === 0) c.push("slomo");
  if (it.type === "photo" && i % 29 === 6) c.push("bursts");
  it.collections = c;
}
// where they were taken, like the indexer's place names, and two trips (like services/trips.py would find)
const TOWNS = { mel: ["Melbourne", "Australia", "in:au:melbourne"], syd: ["Sydney", "Australia", "in:au:sydney"],
  tok: ["Tokyo", "Japan", "in:jp:tokyo"], kyo: ["Kyoto", "Japan", "in:jp:kyoto"], hob: ["Hobart", "Australia", "in:au:hobart"] };
const COUNTRY = { Australia: "in:au", Japan: "in:jp" };
for (const [i, it] of items.entries()) {
  if (i >= 40 && i < 64) it.gps = i % 2 ? { lat: 35.68, lon: 139.69 } : { lat: 35.01, lon: 135.77 }; // Japan
  if (i >= 120 && i < 132) it.gps = { lat: -42.88, lon: 147.33 };                                    // Tasmania
  const g = it.gps;
  const town = !g ? null : g.lat > 30 ? (g.lon > 137 ? "tok" : "kyo") : g.lat < -40 ? "hob" : g.lat < -35 ? "mel" : "syd";
  it.where = town ? `${TOWNS[town][0]}, ${TOWNS[town][1]}` : "";
  it.town = town;
}
const TRIPS = [
  { id: "a00000000001", title: "Japan", towns: ["Tokyo", "Kyoto"], countries: ["Japan"], ids: items.slice(40, 64).map((i) => i.id) },
  { id: "a00000000002", title: "Hobart", towns: ["Hobart"], countries: ["Australia"], ids: items.slice(120, 132).map((i) => i.id) },
].map((t) => {
  const its = t.ids.map((id) => items.find((i) => i.id === id));
  return { ...t, start: its.at(-1).taken_at, end: its[0].taken_at, count: its.length, coverId: its[Math.floor(its.length / 2)].id };
});
const COLLECTIONS = { videos: "Videos", selfies: "Selfies", live: "Live Photos", portrait: "Portraits", panoramas: "Panoramas",
  timelapse: "Time-lapse", slomo: "Slo-mo", bursts: "Bursts", screenshots: "Screenshots", raw: "RAW" };
const byId = new Map(items.map((it) => [it.id, it]));
const albums = new Map([
  ["b00000000001", { id: "b00000000001", name: "Japan 2023", ids: items.slice(40, 64).map((i) => i.id), created_by: "you@example.com" }],
  ["b00000000002", { id: "b00000000002", name: "Mia's first year", ids: items.filter((i) => i.people.includes("Mia")).slice(0, 30).map((i) => i.id) }],
]);
const shares = new Map();
const accounts = [
  { id: "amir", name: "Amir", apple_id: "amir@example.com", status: "linked", keep_days: 365, delete_from_icloud: false, paused: false,
    show_recent: true, session_expires: now() + 40 * DAY, created: 1,
    last_run: { state: "running", started: now() - 1800, updated: now(), progress_done: 1240, progress_total: 4346, task: "t1",
      message: "Batch 3 of 10: downloading from iCloud" } },
  { id: "partner", name: "Sadichhaya", apple_id: "sadichhaya@example.com", status: "needs_reconnect", keep_days: 365, created: 2,
    message: "Apple has updated iCloud's terms and this Apple ID hasn't accepted them yet. Sign in at icloud.com (or open Settings on the iPhone) and accept them, then Reconnect.",
    last_run: { state: "failed", started: now() - 90000, finished: now() - 86000, exit_code: 2, message: "Apple wants you to sign in again." } },
];

// ---------- pictures ----------
function svg(it, big) {
  const c = COLORS[parseInt(it.id, 16) % COLORS.length];
  const [fx, fy] = it.focus;
  const W = big ? it.w : Math.round((it.w / Math.max(it.w, it.h)) * 480);
  const H = big ? it.h : Math.round((it.h / Math.max(it.w, it.h)) * 480);
  const r = Math.min(W, H) * 0.12;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${c}" stop-opacity=".75"/><stop offset="1" stop-color="${c}"/></linearGradient></defs>
<rect width="100%" height="100%" fill="url(#g)"/><circle cx="${W * 0.82}" cy="${H * 0.16}" r="${r * 0.6}" fill="#fff6" />
<circle cx="${fx * W}" cy="${fy * H}" r="${r}" fill="#efcba8"/><rect x="${fx * W - r * 1.3}" y="${fy * H + r}" width="${r * 2.6}" height="${H}" rx="${r * 0.4}" fill="#26283a"/>
</svg>`;
}
const media = (it, kind) => `/media/mock/${kind}/${it.id}.svg`;

// ---------- API ----------
const card = (it) => ({ ...it, thumb_url: media(it, "thumbs"), preview_url: media(it, "previews") });
const page = (list, before, n = 120) => {
  const rest = before ? list.filter((i) => `${i.taken_at}#${i.id}` < before) : list;
  const out = rest.slice(0, n);
  return { items: out.map(card), next: rest.length > n ? `${out.at(-1).taken_at}#${out.at(-1).id}` : null };
};
// hidden / deleted photos (it.place) are out of every library list
const lib = () => items.filter((i) => !i.place);
const forAccount = (q) => (q.account && q.account !== "all" ? lib().filter((i) => i.account === q.account) : lib());
const inPlace = (place) => items.filter((i) => i.place === place);

function route(method, path, q, body) {
  let m;
  if (path === "/api/me") return { email: "you@example.com", role: "owner", admin: true, household: { id: "home", name: "The Smiths" },
    accounts: accounts.map(({ id, name, status, session_expires }) => ({ id, name, status, session_expires })), me_person: PEOPLE[0].id, setup_needed: false };
  if (path === "/api/timeline/months") {
    const c = {};
    const covers = {};
    for (const i of forAccount(q)) {
      const m = i.taken_at.slice(0, 7);
      c[m] = (c[m] || 0) + 1;
      if (!covers[m] || (i.people.length > covers[m].people.length && i.type !== "video")) covers[m] = card(i);
    }
    const months = Object.entries(c).sort((a, b) => (a[0] < b[0] ? 1 : -1));
    return q.covers ? { months, covers } : { months };
  }
  if (path === "/api/timeline") {
    const list = forAccount(q);
    if (q.after) {
      const newer = list.filter((i) => `${i.taken_at}#${i.id}` > q.after).reverse();
      return { items: newer.slice(0, 120).reverse().map(card), next: null, newer: newer.length > 120 };
    }
    return page(list, q.before);
  }
  if (path === "/api/search") {
    const words = (q.q || "").toLowerCase().split(/\s+/).filter(Boolean);
    const hits = forAccount(q).filter((i) => words.some((w) => i.people.some((p) => p.toLowerCase() === w) || i.taken_at.startsWith(w)
      || i.where.toLowerCase().split(/[ ,]+/).includes(w)));
    const place = Object.values(TOWNS).flat().find((n) => words.includes(n.toLowerCase())) || null;
    return { items: hits.slice(0, 100).map(card), next: null, parsed: { people: [], text: place ? "" : q.q, year: null, videos_only: false, place } };
  }
  if (path === "/api/memories") {
    const md = new Date().toISOString().slice(5, 10);
    const groups = [1, 2, 3].map((y) => {
      const year = new Date().getFullYear() - y;
      const found = lib().filter((i) => i.taken_at.startsWith(String(year))).slice(0, 4 + y);
      return { year, years_ago: y, count: found.length, items: found.map(card) };
    }).filter((g) => g.count);
    return { date: md, groups };
  }
  if (path === "/api/items" && method === "GET") return { items: (q.ids || "").split(",").map((id) => byId.get(id)).filter(Boolean).map(card) };
  if ((m = path.match(/^\/api\/items\/([0-9a-f]{20})$/))) {
    const it = byId.get(m[1]);
    const name = `IMG_${parseInt(it.id, 16).toString().padStart(4, "0")}.HEIC`;
    const t = it.town && TOWNS[it.town];
    const location = t ? { label: it.where, town: { id: t[2], name: t[0] }, country: { id: COUNTRY[t[1]], name: t[1] } } : null;
    return { ...card(it), location, video_url: it.type === "live" ? `/media/mock/videos/${it.id}.mp4` : null, // (no real video in the sample data) camera: "iPhone 15 Pro",
      collections: it.place ? [] : it.collections.map((id) => ({ id, name: COLLECTIONS[id] })),
      place: it.place || "library",
      faces: it.people.map((n) => ({ person_id: PEOPLE.find((p) => p.name === n).id, name: n, box: {} })),
      files: [{ name, size: 2_400_000 + parseInt(it.id, 16) * 997, status: it.archived ? "archived" : "in_icloud" }] };
  }
  if ((m = path.match(/^\/api\/items\/([0-9a-f]{20})\/favorite$/))) {
    byId.get(m[1]).fav = method === "PUT";
    return { ok: true, fav: method === "PUT" };
  }
  if (path === "/api/collections") {
    return { collections: Object.entries(COLLECTIONS).map(([id, name]) => {
      const list = forAccount(q).filter((i) => i.collections.includes(id));
      return list.length ? { id, name, count: list.length, cover_url: media(list[0], "thumbs"), focus: list[0].focus, w: list[0].w, h: list[0].h } : null;
    }).filter(Boolean) };
  }
  if ((m = path.match(/^\/api\/collections\/([a-z]+)$/))) {
    const list = forAccount(q).filter((i) => i.collections.includes(m[1]));
    return { collection: { id: m[1], name: COLLECTIONS[m[1]] }, ...page(list, q.before, 60) };
  }
  if (path === "/api/items/hide") {
    let n = 0;
    for (const id of body.item_ids) {
      const it = byId.get(id);
      if (body.hidden !== false && !it.place) { it.place = "hidden"; n++; }
      if (body.hidden === false && it.place === "hidden") { delete it.place; n++; }
    }
    return { changed: n };
  }
  if (path === "/api/items/trash") {
    for (const id of body.item_ids) { const it = byId.get(id); it.wasHidden = it.place === "hidden"; it.place = "deleted"; it.trashed = now(); }
    return { changed: body.item_ids.length, days: 30 };
  }
  if (path === "/api/items/untrash") {
    for (const id of body.item_ids) { const it = byId.get(id); if (it.place === "deleted") it.place = it.wasHidden ? "hidden" : undefined; if (!it.place) delete it.place; }
    return { changed: body.item_ids.length };
  }
  if (path === "/api/hidden") return { ...page(inPlace("hidden"), q.before, 60), days: 30 };
  if (path === "/api/trash" && method === "GET") {
    const r = page(inPlace("deleted"), q.before, 60);
    for (const c of r.items) c.days_left = 30 - Math.floor((now() - byId.get(c.id).trashed) / DAY);
    return { ...r, days: 30 };
  }
  if (path === "/api/trips") {
    return { trips: TRIPS.map((t) => ({ ...t, ids: undefined, cover: card(items.find((i) => i.id === t.coverId)) })) };
  }
  if (path.startsWith("/api/trips/")) {
    const t = TRIPS.find((x) => x.id === path.split("/").pop());
    if (!t) return [404, { error: "That trip isn't here any more." }];
    return { trip: { ...t, ids: undefined, cover: card(items.find((i) => i.id === t.coverId)) },
      items: t.ids.map((id) => card(items.find((i) => i.id === id))).reverse(), next: null };
  }
  if (path === "/api/locations") {
    const n = {};
    for (const it of forAccount(q)) {
      if (!it.town) continue;
      const [town, country, key] = TOWNS[it.town];
      n[key] = n[key] || { id: key, name: town, count: 0, country: false };
      n[COUNTRY[country]] = n[COUNTRY[country]] || { id: COUNTRY[country], name: country, count: 0, country: true };
      n[key].count += 1;
      n[COUNTRY[country]].count += 1;
    }
    return { places: Object.values(n).sort((a, b) => b.count - a.count) };
  }
  if (path === "/api/places") return { hidden: inPlace("hidden").length, deleted: inPlace("deleted").length };
  if (path === "/api/trash/empty") {
    const ids = body.item_ids || inPlace("deleted").map((i) => i.id);
    for (const id of ids) { const i = items.findIndex((x) => x.id === id && x.place === "deleted"); if (i >= 0) { byId.delete(id); items.splice(i, 1); } }
    for (const a of albums.values()) a.ids = a.ids.filter((id) => byId.has(id));
    return { ok: true };
  }
  if (path === "/api/favorites" && method === "GET") return { items: lib().filter((i) => i.fav).map(card), next: null };
  if (path === "/api/favorites") {
    for (const id of body.item_ids) byId.get(id).fav = body.fav;
    return { ok: true, count: body.item_ids.length };
  }
  if (path === "/api/items/download") return { files: body.item_ids.map((id) => ({ id, name: `${id}.svg`, url: media(byId.get(id), "previews") })) };
  if (path === "/api/items/restore" || /\/restore$/.test(path)) return { started: 1, message: "(Sample data) Originals would be back within 12 hours." };
  if (path === "/api/albums" && method === "GET") return { albums: [...albums.values()].map((a) => ({ id: a.id, name: a.name, count: a.ids.length, cover_url: a.ids[0] ? media(byId.get(a.ids[0]), "thumbs") : null })) };
  if (path === "/api/albums") {
    const id = Math.random().toString(16).slice(2, 14).padEnd(12, "0");
    albums.set(id, { id, name: body.name, ids: [...(body.item_ids || [])] });
    return { id, name: body.name, count: (body.item_ids || []).length };
  }
  if ((m = path.match(/^\/api\/albums\/([0-9a-f]{12})(\/.*)?$/))) {
    const a = albums.get(m[1]);
    if (!a) return [404, { error: "not found" }];
    const sub = m[2] || "";
    if (!sub && method === "GET") return { album: { id: a.id, name: a.name, count: a.ids.length }, items: a.ids.map((id) => byId.get(id)).filter((i) => i && !i.place).map(card), next: null };
    if (!sub && method === "PATCH") { a.name = body.name ?? a.name; return { ok: true }; }
    if (!sub && method === "DELETE") { albums.delete(a.id); return { ok: true }; }
    if (sub === "/items") { const before = a.ids.length; a.ids = [...new Set([...a.ids, ...body.item_ids])]; return { ok: true, added: a.ids.length - before }; }
    if (sub === "/items/remove") { const before = a.ids.length; a.ids = a.ids.filter((id) => !body.item_ids.includes(id)); return { ok: true, removed: before - a.ids.length }; }
    if (sub.startsWith("/items/")) { a.ids = a.ids.filter((id) => id !== sub.slice(7)); return { ok: true }; }
    if (sub === "/shares" && method === "GET") return { shares: [...shares.values()].filter((s) => s.album === a.id) };
    if (sub === "/shares") {
      const token = Math.random().toString(36).slice(2).padEnd(32, "x");
      const s = { token, album: a.id, expires: now() + body.days * DAY, created: now(), views: 0 };
      shares.set(token, s);
      return s;
    }
    if (sub.startsWith("/shares/")) { shares.delete(sub.slice(8)); return { ok: true }; }
  }
  if ((m = path.match(/^\/api\/public\/shares\/(.+)$/))) {
    const s = shares.get(m[1]);
    if (!s) return [404, { error: "This link has expired or been turned off." }];
    const a = albums.get(s.album);
    return { album: { name: a.name, count: a.ids.length }, from: "The Smiths", expires: s.expires, items: a.ids.map((id) => card(byId.get(id))), next: null };
  }
  if (path === "/api/map") return { points: forAccount(q).filter((i) => i.gps).map((i) => [i.id, i.gps.lat, i.gps.lon, i.taken_at.slice(0, 10)]) };
  if (path === "/api/people") return { people: PEOPLE.map((p) => ({ id: p.id, name: p.name, aliases: p.aliases, hidden: false,
    count: p.face_count, is_me: p.id === PEOPLE[0].id, cover_url: media(items.find((i) => i.people.includes(p.name)) || items[0], "thumbs"),
    cover_box: { left: 0.25, top: 0.1, width: 0.5, height: 0.5 } })) };
  if ((m = path.match(/^\/api\/people\/([0-9a-f]{12})\/items$/))) {
    const p = PEOPLE.find((x) => x.id === m[1]);
    return { items: lib().filter((i) => i.people.includes(p.name)).map(card), next: null };
  }
  if ((m = path.match(/^\/api\/people\/([0-9a-f]{12})$/))) { Object.assign(PEOPLE.find((x) => x.id === m[1]), body); return { ok: true }; }
  if (path === "/api/accounts" && method === "GET") {
    const run = accounts[0].last_run;
    run.progress_done = Math.min(run.progress_total, run.progress_done + 7);
    run.updated = now();
    return { accounts };
  }
  if ((m = path.match(/^\/api\/accounts\/([a-z0-9-]+)\/runs$/))) return { runs: [{ state: "ok", started: now() - 40 * DAY, finished: now() - 40 * DAY + 5400, files: 812, message: "Archived 812 new files (6.2 GB)." }] };
  if ((m = path.match(/^\/api\/accounts\/([a-z0-9-]+)\/activity$/))) {
    const t = now() - 300;
    return { running: m[1] === "amir", lines: ["Restoring iCloud session", "Listing your iCloud library", "iCloud has 5,450 photos and videos",
      "To archive: 4,346 photos and videos (45.9 GB)", "Batch 3 of 10: downloaded 120 of 410"].map((text, k) => ({ t: t + k * 40, level: "info", text })) };
  }
  if (path.startsWith("/api/accounts")) return [400, { error: "(Sample data) Accounts can't be changed in the local preview." }];
  if (path === "/api/members") return { members: [{ email: "you@example.com", role: "owner", status: "active", name: "You" },
    { email: "gran@example.com", role: "member", status: "invited" }] };
  if (path === "/api/storage") return { accounts: [], totals: { originals_bytes: 48.2e9, originals_files: 5210, previews_bytes: 3.4e9, freed_bytes: 0 },
    monthly_storage_usd: 0.18, prices: { archive_gb: 0.002, standard_gb: 0.025 }, updated: now() - 7200 };
  if (path === "/api/storage/refresh") return { ok: true, message: "(Sample data) Counting." };
  if (path === "/api/auth/logout") return { logout_url: "/" };
  return [404, { error: `(Sample data) ${method} ${path} isn't faked` }];
}

/** Vite plugin: answers /api/* and /media/mock/* from the sample data. */
export function mockApi() {
  return {
    name: "keepsake-mock-api",
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const url = new URL(req.url, "http://localhost");
        let m;
        if ((m = url.pathname.match(/^\/media\/mock\/(thumbs|previews)\/([0-9a-f]{20})\.svg$/))) {
          const it = byId.get(m[2]);
          res.setHeader("content-type", "image/svg+xml");
          res.setHeader("cache-control", "private, max-age=86400");
          return res.end(svg(it, m[1] === "previews"));
        }
        if (!url.pathname.startsWith("/api/")) return next();
        let body = {};
        if (req.method !== "GET") {
          const chunks = [];
          for await (const c of req) chunks.push(c);
          try { body = JSON.parse(Buffer.concat(chunks).toString() || "{}"); } catch { body = {}; }
        }
        let out = route(req.method, url.pathname, Object.fromEntries(url.searchParams), body);
        let status = 200;
        if (Array.isArray(out)) [status, out] = out;
        await new Promise((r) => setTimeout(r, 120)); // a little network delay, like the real thing
        res.statusCode = status;
        res.setHeader("content-type", "application/json");
        res.end(JSON.stringify(out));
      });
    },
  };
}
