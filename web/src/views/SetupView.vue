<script setup>
// First-run setup for a new Keepsake owner: name the family, connect iCloud, invite family.
import { ref } from "vue";
import { useRouter } from "vue-router";
import AccountLinker from "@/components/settings/AccountLinker.vue";
import { api } from "@/lib/api.js";
import { refreshSession, session, toast, toastError } from "@/lib/session.js";

const router = useRouter();
const step = ref(1);
const familyName = ref(session.household.name === "Our family" ? "" : session.household.name);
const inviteEmail = ref("");
const invited = ref([]);

async function saveName() {
  try {
    if (familyName.value.trim()) await api.renameHousehold(familyName.value.trim());
    step.value = 2;
  } catch (err) {
    toastError(err);
  }
}

async function invite() {
  try {
    const r = await api.invite(inviteEmail.value.trim(), "member");
    invited.value.push(inviteEmail.value.trim());
    inviteEmail.value = "";
    toast(r.message);
  } catch (err) {
    toastError(err);
  }
}

async function finish() {
  await refreshSession().catch(() => {});
  session.setupNeeded = false;
  router.replace("/");
}
</script>

<template>
  <main class="setup">
    <div class="card wide">
      <header>
        <img src="/icon.svg" alt="" width="40" height="40" />
        <ol class="steps" aria-label="Setup steps">
          <li :class="{ on: step >= 1 }">Your family</li>
          <li :class="{ on: step >= 2 }">Connect iCloud</li>
          <li :class="{ on: step >= 3 }">Invite family</li>
        </ol>
      </header>

      <section v-if="step === 1">
        <h1>Welcome to Keepsake</h1>
        <p class="muted">Keepsake moves your older photos out of iCloud into very cheap, safe storage in your own AWS account, and makes them easy to find again.</p>
        <form @submit.prevent="saveName">
          <label class="field"><span>What should we call your family?</span>
            <input v-model="familyName" class="input" placeholder="e.g. The Smiths" maxlength="60" />
          </label>
          <button class="btn primary" type="submit">Continue</button>
        </form>
      </section>

      <section v-else-if="step === 2">
        <h1>Connect an iCloud account</h1>
        <p class="muted">Start with your own. You can add everyone else's later in Settings.</p>
        <AccountLinker @done="step = 3" @cancel="step = 3" />
      </section>

      <section v-else>
        <h1>Invite your family</h1>
        <p class="muted">They'll get an email to create their sign-in. Everyone sees the whole family's photos and can name faces.</p>
        <form class="invite" @submit.prevent="invite">
          <input v-model="inviteEmail" class="input" type="email" required placeholder="partner@example.com" aria-label="Email" />
          <button class="btn" type="submit">Invite</button>
        </form>
        <ul v-if="invited.length" class="invited">
          <li v-for="e in invited" :key="e">✓ {{ e }}</li>
        </ul>
        <button class="btn primary" @click="finish">Go to my photos</button>
      </section>
    </div>
  </main>
</template>

<style scoped>
.setup { min-height: 100dvh; display: grid; place-items: center; padding: 16px;
  background: radial-gradient(1200px 600px at 50% -10%, color-mix(in srgb, var(--accent) 14%, transparent), transparent); }
.wide { width: 100%; max-width: 560px; padding: 24px; }
header { display: flex; align-items: center; gap: 14px; margin-bottom: 18px; }
.steps { display: flex; gap: 6px; list-style: none; margin: 0; padding: 0; flex-wrap: wrap; }
.steps li { font-size: 12px; padding: 4px 10px; border-radius: 999px; background: var(--surface-2); color: var(--muted); }
.steps li.on { background: color-mix(in srgb, var(--accent) 18%, transparent); color: var(--text); font-weight: 600; }
h1 { font-family: var(--font-display); font-size: 26px; margin: 0 0 6px; }
section > p { margin: 0 0 18px; }
.invite { display: flex; gap: 8px; margin-bottom: 10px; }
.invited { list-style: none; padding: 0; margin: 0 0 16px; color: var(--muted); }
</style>
