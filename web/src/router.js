import { createRouter, createWebHistory } from "vue-router";
import { ensureSession, session } from "@/lib/session.js";
import PhotosView from "@/views/PhotosView.vue";

export function createKeepsakeRouter() {
  const router = createRouter({
    history: createWebHistory(),
    routes: [
      { path: "/", name: "photos", component: PhotosView },
      { path: "/people/:id?", name: "people", component: () => import("./views/PeopleView.vue") },
      { path: "/albums", name: "albums", component: () => import("./views/AlbumsView.vue") },
      { path: "/albums/:id", name: "album", component: () => import("./views/AlbumView.vue") },
      { path: "/hidden", name: "hidden", component: () => import("./views/PlaceView.vue"), meta: { place: "hidden" } },
      { path: "/deleted", name: "deleted", component: () => import("./views/PlaceView.vue"), meta: { place: "deleted" } },
      { path: "/collections/:id", name: "collection", component: () => import("./views/CollectionView.vue") },
      { path: "/map", name: "map", component: () => import("./views/MapView.vue") },
      { path: "/settings", name: "settings", component: () => import("./views/SettingsView.vue") },
      { path: "/setup", name: "setup", component: () => import("./views/SetupView.vue"), meta: { bare: true } },
      { path: "/s/:token", name: "shared", component: () => import("./views/SharedAlbumView.vue"), meta: { public: true, bare: true } },
      { path: "/signin", name: "signin", component: () => import("./views/SignInView.vue"), meta: { public: true, bare: true } },
      { path: "/:pathMatch(.*)*", redirect: "/" },
    ],
    scrollBehavior: (to, from, saved) => saved || (to.path !== from.path ? { top: 0 } : undefined),
  });

  // Every page except sign-in needs a session. New owners go through setup first.
  router.beforeEach(async (to) => {
    if (to.meta.public) return true;
    try {
      await ensureSession();
    } catch (err) {
      if (err.status === 401) return { name: "signin", query: to.fullPath !== "/" ? { next: to.fullPath } : {} };
      return true; // offline etc.: let the page show its own error
    }
    if (session.setupNeeded && to.name !== "setup" && to.name !== "settings") return { name: "setup" };
    return true;
  });

  return router;
}
