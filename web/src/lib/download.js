// Save photos to the device. One file downloads as itself; several go into one .zip, built in the browser
// (photos and videos are already compressed, so they're stored as-is: fast and no quality change).
import { Zip, ZipPassThrough } from "fflate";

function save(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

async function fetchBytes(url) {
  // no-store: the same image may be cached from an <img> without CORS headers
  const res = await fetch(url, { cache: "no-store", credentials: "same-origin" }); // /media/ needs the photo cookies
  if (!res.ok) throw new Error(`download failed (${res.status})`);
  return new Uint8Array(await res.arrayBuffer());
}

function uniqueNames(files) {
  const seen = new Map();
  return files.map((f) => {
    const n = seen.get(f.name) || 0;
    seen.set(f.name, n + 1);
    if (!n) return f;
    const dot = f.name.lastIndexOf(".");
    return { ...f, name: `${f.name.slice(0, dot)} (${n + 1})${f.name.slice(dot)}` };
  });
}

/**
 * files: [{name, url}]. onProgress(done, total). Returns the number of files saved.
 * Files that fail are skipped (and counted in the error if all fail).
 */
export async function downloadFiles(files, zipName, onProgress = () => {}) {
  files = uniqueNames(files);
  if (files.length === 1) {
    save(new Blob([await fetchBytes(files[0].url)]), files[0].name);
    onProgress(1, 1);
    return 1;
  }
  const chunks = [];
  let failed = 0;
  const zip = new Zip((err, chunk) => {
    if (!err) chunks.push(chunk);
  });
  let done = 0;
  const queue = [...files];
  const results = new Map();
  // fetch a few at a time, add to the zip in order
  async function worker() {
    while (queue.length) {
      const f = queue.shift();
      try {
        results.set(f, await fetchBytes(f.url));
      } catch {
        results.set(f, null);
      }
      onProgress(++done, files.length);
    }
  }
  await Promise.all(Array.from({ length: 4 }, worker));
  for (const f of files) {
    const data = results.get(f);
    if (!data) {
      failed++;
      continue;
    }
    const entry = new ZipPassThrough(f.name);
    zip.add(entry);
    entry.push(data, true);
  }
  zip.end();
  if (failed === files.length) throw new Error("Couldn't download those photos. Check your connection and try again.");
  save(new Blob(chunks, { type: "application/zip" }), zipName);
  return files.length - failed;
}
