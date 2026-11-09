import { createApp } from "vue";
import App from "./App.vue";
import { createKeepsakeRouter } from "./router.js";
import { onSignedOut } from "@/lib/api.js";
import { watchInstall } from "@/lib/install.js";
import { watchMediaErrors } from "@/lib/media.js";
import "./styles/main.css";

const router = createKeepsakeRouter();
onSignedOut.addEventListener("signedout", () => {
  const current = router.currentRoute.value;
  if (!current.meta.public) router.push({ name: "signin", query: current.fullPath !== "/" ? { next: current.fullPath } : {} });
});
watchInstall();
watchMediaErrors();
createApp(App).use(router).mount("#app");
