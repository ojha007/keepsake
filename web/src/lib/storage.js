// Browser storage that never throws (private mode, blocked storage, etc.).
function safe(fn, fallback = null) {
  try {
    return fn();
  } catch {
    return fallback;
  }
}

export const storage = {
  get: (k) => safe(() => localStorage.getItem(k)),
  set: (k, v) => safe(() => localStorage.setItem(k, v)),
  remove: (k) => safe(() => localStorage.removeItem(k)),
  getJSON: (k) => safe(() => JSON.parse(localStorage.getItem(k) || "null")),
  setJSON: (k, v) => safe(() => localStorage.setItem(k, JSON.stringify(v))),
  getSession: (k) => safe(() => sessionStorage.getItem(k)),
  setSession: (k, v) => safe(() => sessionStorage.setItem(k, v)),
};
