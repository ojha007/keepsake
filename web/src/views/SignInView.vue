<script setup>
import { computed } from "vue";
import { useRoute } from "vue-router";
import { signIn, signInErrors } from "../lib/auth.js";

const route = useRoute();
const next = (route.query.next || "/").toString();
const error = computed(() => signInErrors[route.query.error] || "");
</script>

<template>
  <main class="signin">
    <div class="card-in">
      <img src="/icon.svg" alt="" width="72" height="72" />
      <h1>Keepsake</h1>
      <p class="muted">The family photo archive. Every photo kept safe, and easy to find.</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button class="btn primary big" @click="signIn(next)">Sign in</button>
      <p class="small muted">Invited by your family? <a href="#" @click.prevent="signIn(next, 'sign-up')">Create your sign-in</a></p>
    </div>
  </main>
</template>

<style scoped>
.signin { min-height: 100dvh; display: grid; place-items: center; padding: 16px;
  background: radial-gradient(1200px 600px at 50% -10%, color-mix(in srgb, var(--accent) 16%, transparent), transparent); }
.card-in { text-align: center; max-width: 380px; }
img { margin: 0 auto 14px; }
h1 { font-family: var(--font-display); font-size: 38px; margin: 0 0 6px; }
p { margin: 0 0 22px; }
.error { background: color-mix(in srgb, var(--danger) 12%, transparent); color: var(--text); padding: 10px 14px; border-radius: 12px; font-size: 14px; }
.big { padding: 12px 28px; font-size: 16px; }
.small { font-size: 13px; margin-top: 22px; }
</style>
