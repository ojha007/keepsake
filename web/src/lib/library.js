// Hiding, deleting and recovering photos, shared by the viewer and the selection bar.
// Each action updates the list on screen straight away and offers Undo.
import { api } from "@/lib/api.js";
import { plural } from "@/lib/format.js";
import { toast, toastError } from "@/lib/session.js";

const newestFirst = (a, b) => (a.taken_at === b.taken_at ? (a.id < b.id ? 1 : -1) : a.taken_at < b.taken_at ? 1 : -1);

/** Take these photos out of a list shown on screen. */
export function dropItems(list, ids) {
  const gone = new Set(ids);
  for (let i = list.length - 1; i >= 0; i--) if (gone.has(list[i].id)) list.splice(i, 1);
}

/** Put photos back into a newest-first list (after Undo). */
export function putBack(list, items) {
  const have = new Set(list.map((it) => it.id));
  for (const it of items) if (!have.has(it.id)) list.push(it);
  list.sort(newestFirst);
}

const ACTIONS = {
  hide: { call: (ids) => api.hide(ids, true), undo: (ids) => api.hide(ids, false),
    done: (n) => (n === 1 ? "Photo hidden" : `${n} photos hidden`) },
  unhide: { call: (ids) => api.hide(ids, false), undo: (ids) => api.hide(ids, true),
    done: (n) => `${plural(n, "photo")} back in your library` },
  delete: { call: (ids) => api.trash(ids), undo: (ids) => api.untrash(ids),
    done: (n) => `${n === 1 ? "Moved" : `Moved ${n} photos`} to Recently Deleted` },
  recover: { call: (ids) => api.untrash(ids), undo: (ids) => api.trash(ids),
    done: (n) => `Recovered ${plural(n, "photo")}` },
};

/** Hide / unhide / delete / recover these photos; they leave `list` (the one on screen). Returns true when done.
 *  `before` runs once the server has agreed, just before the list changes (the viewer moves to the next photo). */
export async function moveItems(kind, list, items, before = null) {
  const a = ACTIONS[kind];
  const ids = items.map((it) => it.id);
  try {
    await a.call(ids);
  } catch (err) {
    toastError(err);
    return false;
  }
  const taken = items.slice();
  if (before) await before();
  dropItems(list, ids);
  toast(a.done(ids.length), "info", {
    label: "Undo",
    run: async () => {
      try {
        await a.undo(ids);
        putBack(list, taken);
      } catch (err) {
        toastError(err);
      }
    },
  });
  return true;
}

/** Erase photos in Recently Deleted for good (all of them when `items` is null). Asks first. */
export async function eraseItems(list, items, before = null) {
  const n = items ? items.length : list.length;
  const what = items ? plural(n, "photo") : "everything in Recently Deleted";
  if (!window.confirm(`Erase ${what} for good? The originals and previews are removed from the archive and can't be recovered.`)) return false;
  try {
    await api.emptyTrash(items ? items.map((it) => it.id) : null);
  } catch (err) {
    toastError(err);
    return false;
  }
  if (before) await before();
  if (items) dropItems(list, items.map((it) => it.id));
  else list.splice(0);
  toast(items ? `Erasing ${plural(n, "photo")}…` : "Erasing Recently Deleted…");
  return true;
}
