// App-wide state: who is signed in, their household and iCloud accounts, and toasts.
import { reactive } from "vue";
import { api } from "./api.js";
import { storage } from "./storage.js";

export const session = reactive({
  ready: false,
  email: "",
  role: "",
  admin: false,
  household: { id: "", name: "" },
  accounts: [], // [{id, name, status, message}]
  setupNeeded: false,
  account: storage.get("keepsake.account") || "all", // timeline filter
});

let loading = null;

/** Load who-am-I once (or again with force). Rejects with ApiError(401) when signed out. */
export function ensureSession(force = false) {
  if (!loading || force) {
    loading = api.me().then((me) => {
      Object.assign(session, {
        ready: true, email: me.email, role: me.role, admin: me.admin, household: me.household,
        accounts: me.accounts, setupNeeded: me.setup_needed,
      });
      if (session.account !== "all" && !session.accounts.some((a) => a.id === session.account)) session.account = "all";
      return session;
    }).catch((err) => {
      loading = null;
      throw err;
    });
  }
  return loading;
}

export const refreshSession = () => ensureSession(true);

export function setAccountFilter(id) {
  session.account = id;
  storage.set("keepsake.account", id);
}

export const accountName = (id) => session.accounts.find((a) => a.id === id)?.name || id;

export const toasts = reactive({ items: [] });
let nextToast = 1;

export function toast(message, kind = "info") {
  const id = nextToast++;
  toasts.items.push({ id, message, kind });
  setTimeout(() => {
    toasts.items = toasts.items.filter((t) => t.id !== id);
  }, 4500);
}

export function toastError(err) {
  if (err?.status === 401) return; // the sign-in page takes over
  toast(err?.message || "Something went wrong", "error");
}
