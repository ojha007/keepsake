// Sign-in is handled by the API (WorkOS AuthKit, server-side). The browser only holds an HttpOnly
// session cookie it can't read, so these helpers just navigate to the right places.
import { config } from "@/lib/config.js";

/** Go to the WorkOS sign-in page; come back to `next` afterwards. */
export function signIn(next = "/", screen = "sign-in") {
  const params = new URLSearchParams({ next, screen });
  window.location.assign(`${config.apiUrl}/api/auth/login?${params}`);
}

/** End the Keepsake session (or, with everywhere, every one of this person's sessions), then the WorkOS session. */
export async function signOut(everywhere = false) {
  let url = "/signin";
  try {
    const path = everywhere ? "/api/auth/logout-all" : "/api/auth/logout";
    const res = await fetch(`${config.apiUrl}${path}`, { method: "POST", headers: { "X-Keepsake": "1" } });
    url = (await res.json()).logout_url || url;
  } catch {
    // signed out locally either way
  }
  window.location.assign(url);
}

export const signInErrors = {
  no_access: "That account doesn't have access to this Keepsake yet. Ask whoever runs it in your family to invite you.",
  expired: "Sign-in took too long. Please try again.",
  unverified: "Please verify your email address with the sign-in service first.",
};
