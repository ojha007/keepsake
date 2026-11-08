// Keepsake service worker: makes the app installable and opens instantly (and offline) after the first visit.
// Only the app itself is cached. The API, sign-in and photos (signed links that expire) always go to the network.
const CACHE = "keepsake-app-v1";
const SHELL = ["/", "/icon.svg", "/icon-192.png", "/manifest.webmanifest"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

async function networkFirst(request, fallback) {
  try {
    const res = await fetch(request);
    if (res.ok) (await caches.open(CACHE)).put(fallback || request, res.clone());
    return res;
  } catch (err) {
    const hit = await caches.match(fallback || request);
    if (hit) return hit;
    throw err;
  }
}

async function cacheFirst(request) {
  const hit = await caches.match(request);
  if (hit) return hit;
  const res = await fetch(request);
  if (res.ok) (await caches.open(CACHE)).put(request, res.clone());
  return res;
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;
  if (req.mode === "navigate") e.respondWith(networkFirst(req, "/")); // every page is the same app
  else if (url.pathname.startsWith("/assets/")) e.respondWith(cacheFirst(req)); // fingerprinted: never change
  else e.respondWith(networkFirst(req));
});
