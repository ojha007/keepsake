// Small client for the Keepsake API. The session cookie is sent automatically (same domain);
// the X-Keepsake header protects every change against cross-site requests.
import { config } from "@/lib/config.js";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

/** Fired when the session has ended, so the app can show the sign-in page. */
export const onSignedOut = new EventTarget();

async function request(path, { method = "GET", body } = {}) {
  let res;
  try {
    res = await fetch(`${config.apiUrl}${path}`, {
      method,
      credentials: "same-origin",
      headers: { "X-Keepsake": "1", ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Can't reach Keepsake. Check your connection.", 0);
  }
  const data = await res.json().catch(() => ({}));
  if (res.status === 401) {
    onSignedOut.dispatchEvent(new Event("signedout"));
    throw new ApiError(data.error || "Please sign in", 401);
  }
  if (!res.ok) throw new ApiError(data.error || `Something went wrong (${res.status})`, res.status);
  return data;
}

// A search can land on a server that's still starting up (API Gateway answers 502-504 after 30 s). Try again a
// couple of times before showing an error: the next try almost always finds it ready.
const RETRY_STATUS = new Set([502, 503, 504]);
async function retrying(path, tries = 3) {
  for (let i = 1; ; i++) {
    try {
      return await request(path);
    } catch (e) {
      if (i >= tries || !RETRY_STATUS.has(e.status)) throw e;
      await new Promise((r) => setTimeout(r, 1500 * i));
    }
  }
}

const qs = (params) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") p.set(k, v);
  const s = p.toString();
  return s ? `?${s}` : "";
};

const enc = encodeURIComponent;

export const api = {
  me: () => request("/api/me"),
  renameHousehold: (name) => request("/api/household", { method: "PATCH", body: { name } }),

  timeline: ({ account, before, after } = {}) => request(`/api/timeline${qs({ account, before, after })}`),
  timelineMonths: (account, covers = false) => request(`/api/timeline/months${qs({ account, covers: covers ? 1 : undefined })}`),
  search: ({ q, account }) => retrying(`/api/search${qs({ q, account })}`),
  item: (id) => request(`/api/items/${id}`),
  restore: (id) => request(`/api/items/${id}/restore`, { method: "POST" }),

  people: ({ all } = {}) => request(`/api/people${qs({ all: all ? 1 : "" })}`),
  personItems: (id, before) => request(`/api/people/${id}/items${qs({ before })}`),
  updatePerson: (id, changes) => request(`/api/people/${id}`, { method: "PATCH", body: changes }),
  mergePerson: (id, into) => request(`/api/people/${id}/merge`, { method: "POST", body: { into } }),
  faceSuggestions: () => request("/api/faces/suggestions"),
  notSamePerson: (id, other) => request(`/api/people/${id}/not-same`, { method: "POST", body: { other } }),
  duplicates: (from) => request(`/api/duplicates${qs({ from })}`),
  notDuplicates: (itemIds) => request("/api/duplicates/dismiss", { method: "POST", body: { item_ids: itemIds } }),

  accounts: () => request("/api/accounts"),
  account: (id) => request(`/api/accounts/${id}`),
  addAccount: (fields) => request("/api/accounts", { method: "POST", body: fields }),
  updateAccount: (id, changes) => request(`/api/accounts/${id}`, { method: "PATCH", body: changes }),
  removeAccount: (id) => request(`/api/accounts/${id}`, { method: "DELETE" }),
  reconnectAccount: (id, password) => request(`/api/accounts/${id}/link`, { method: "POST", body: password ? { password } : {} }),
  sendCode: (id, code) => request(`/api/accounts/${id}/code`, { method: "POST", body: { code } }),
  runAccount: (id) => request(`/api/accounts/${id}/run`, { method: "POST" }),

  runs: (id) => request(`/api/accounts/${id}/runs`),
  activity: (id) => request(`/api/accounts/${id}/activity`),

  itemsByIds: (ids) => request(`/api/items${qs({ ids: ids.join(",") })}`),
  favorite: (id, on) => request(`/api/items/${id}/favorite`, { method: on ? "PUT" : "DELETE" }),
  favorites: () => request("/api/favorites"),
  albums: () => request("/api/albums"),
  collections: () => request("/api/collections"),
  trips: (account) => request(`/api/trips${qs({ account })}`),
  trip: (id) => request(`/api/trips/${id}`),
  locations: () => request("/api/locations"),
  collection: (id, before) => request(`/api/collections/${id}${qs({ before })}`),
  album: (id, before) => request(`/api/albums/${id}${qs({ before })}`),
  createAlbum: (name, itemIds = []) => request("/api/albums", { method: "POST", body: { name, item_ids: itemIds } }),
  updateAlbum: (id, changes) => request(`/api/albums/${id}`, { method: "PATCH", body: changes }),
  deleteAlbum: (id) => request(`/api/albums/${id}`, { method: "DELETE" }),
  addToAlbum: (id, itemIds) => request(`/api/albums/${id}/items`, { method: "POST", body: { item_ids: itemIds } }),
  removeFromAlbum: (id, itemId) => request(`/api/albums/${id}/items/${itemId}`, { method: "DELETE" }),
  removeManyFromAlbum: (id, itemIds) => request(`/api/albums/${id}/items/remove`, { method: "POST", body: { item_ids: itemIds } }),
  hide: (itemIds, hidden = true) => request("/api/items/hide", { method: "POST", body: { item_ids: itemIds, hidden } }),
  trash: (itemIds) => request("/api/items/trash", { method: "POST", body: { item_ids: itemIds } }),
  untrash: (itemIds) => request("/api/items/untrash", { method: "POST", body: { item_ids: itemIds } }),
  hidden: (before) => request(`/api/hidden${qs({ before })}`),
  deleted: (before) => request(`/api/trash${qs({ before })}`),
  places: () => request("/api/places"),
  emptyTrash: (itemIds) => request("/api/trash/empty", { method: "POST", body: itemIds ? { item_ids: itemIds } : {} }),
  favoriteMany: (itemIds, fav) => request("/api/favorites", { method: "POST", body: { item_ids: itemIds, fav } }),
  downloadLinks: (itemIds) => request("/api/items/download", { method: "POST", body: { item_ids: itemIds } }),
  restoreMany: (itemIds) => request("/api/items/restore", { method: "POST", body: { item_ids: itemIds } }),
  shares: (albumId) => request(`/api/albums/${albumId}/shares`),
  createShare: (albumId, days) => request(`/api/albums/${albumId}/shares`, { method: "POST", body: { days } }),
  deleteShare: (albumId, token) => request(`/api/albums/${albumId}/shares/${token}`, { method: "DELETE" }),
  publicShare: (token, before) => request(`/api/public/shares/${encodeURIComponent(token)}${qs({ before })}`),
  storage: () => request("/api/storage"),
  refreshStorage: () => request("/api/storage/refresh", { method: "POST" }),
  mapPoints: (account) => request(`/api/map${qs({ account })}`),
  memories: () => request(`/api/memories${qs({ tz: -new Date().getTimezoneOffset() })}`),

  members: () => request("/api/members"),
  invite: (email, role) => request("/api/members", { method: "POST", body: { email, role } }),
  setRole: (email, role) => request(`/api/members/${enc(email)}`, { method: "PATCH", body: { role } }),
  removeMember: (email) => request(`/api/members/${enc(email)}`, { method: "DELETE" }),
};
