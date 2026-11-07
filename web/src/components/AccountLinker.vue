<script setup>
// Connect (or reconnect) an iCloud account entirely in the browser:
//   1. Apple ID + password  ->  2. Keepsake starts a secure job that signs in to Apple
//   3. Apple sends a 6-digit code to your devices; type it here  ->  4. Connected
import { computed, onBeforeUnmount, ref } from "vue";
import { api } from "../lib/api.js";
import { refreshSession, toast, toastError } from "../lib/session.js";

const props = defineProps({
  account: { type: Object, default: null }, // set when reconnecting
});
const emit = defineEmits(["done", "cancel"]);

const name = ref("");
const appleId = ref("");
const password = ref("");
const code = ref("");
const current = ref(props.account);
const busy = ref(false);
// "form" until the user submits; after that the step follows the account's status from the server
const IN_PROGRESS = ["new", "linking", "verifying", "needs_code"];
const phase = ref(props.account && IN_PROGRESS.includes(props.account.status) ? "progress" : "form");
let timer = null;

// After a failed first attempt the account already exists, so "try again" reconnects it
const existing = computed(() => props.account || current.value);

const step = computed(() => {
  if (phase.value === "form") return "form";
  const s = current.value?.status;
  if (s === "needs_code") return "code";
  if (s === "linked") return "done";
  if (s === "failed" || s === "needs_reconnect") return "failed";
  return "waiting";
});

function poll() {
  clearTimeout(timer);
  timer = setTimeout(async () => {
    try {
      current.value = await api.account(current.value.id);
    } catch (err) {
      toastError(err);
    }
    if (IN_PROGRESS.includes(current.value.status)) poll();
    else if (current.value.status === "linked") refreshSession();
  }, 3000);
}
onBeforeUnmount(() => clearTimeout(timer));
if (phase.value === "progress") poll(); // reopened while a connection was already in progress

async function connect() {
  busy.value = true;
  try {
    current.value = existing.value
      ? await api.reconnectAccount(existing.value.id, password.value || undefined)
      : await api.addAccount({ name: name.value.trim(), apple_id: appleId.value.trim(), password: password.value });
    password.value = "";
    phase.value = "progress";
    poll();
  } catch (err) {
    toastError(err);
  } finally {
    busy.value = false;
  }
}

async function submitCode() {
  busy.value = true;
  try {
    current.value = await api.sendCode(current.value.id, code.value);
    code.value = "";
    poll();
  } catch (err) {
    toastError(err);
  } finally {
    busy.value = false;
  }
}

async function archiveNow() {
  try {
    await api.runAccount(current.value.id);
    toast("First archive started. It can take a few hours; you can close this page.");
    emit("done", current.value);
  } catch (err) {
    toastError(err);
  }
}

function tryAgain() {
  phase.value = "form";
}
</script>

<template>
  <div class="linker">
    <!-- 1. details -->
    <form v-if="step === 'form'" @submit.prevent="connect">
      <template v-if="!existing">
        <label class="field"><span>Whose iCloud is this?</span>
          <input v-model="name" class="input" required maxlength="40" placeholder="e.g. Amir" autocomplete="off" />
        </label>
        <label class="field"><span>Apple ID (email)</span>
          <input v-model="appleId" class="input" type="email" required autocomplete="off" autocapitalize="off" placeholder="name@icloud.com" />
        </label>
      </template>
      <p v-else class="muted">Connecting <b>{{ existing.name }}</b> ({{ existing.apple_id }}).</p>
      <label class="field"><span>Apple ID password{{ existing ? " (leave empty to use the saved one)" : "" }}</span>
        <input v-model="password" class="input" type="password" :required="!existing" autocomplete="off" />
      </label>
      <p class="fine muted">
        Your password is stored encrypted in your own AWS account and is only used by Keepsake's archiver to sign in to iCloud,
        the same way icloud.com does. Apple will send a code to your devices next.
      </p>
      <div class="row">
        <button class="btn primary" type="submit" :disabled="busy">{{ busy ? "Starting…" : existing ? "Reconnect" : "Connect iCloud" }}</button>
        <button class="btn ghost" type="button" @click="emit('cancel')">Cancel</button>
      </div>
    </form>

    <!-- 2. waiting for Apple -->
    <div v-else-if="step === 'waiting'" class="state">
      <div class="spinner" aria-hidden="true"></div>
      <h3>{{ current.status === "verifying" ? "Checking the code…" : "Contacting Apple…" }}</h3>
      <p class="muted">{{ current.message && !/^(Contacting Apple|Checking the code)/.test(current.message) ? current.message : "This usually takes under a minute." }}</p>
    </div>

    <!-- 3. code -->
    <form v-else-if="step === 'code'" class="state" @submit.prevent="submitCode">
      <div class="icon" aria-hidden="true">📱</div>
      <h3>Enter the code from your Apple device</h3>
      <p class="muted">Apple just sent a 6-digit code to the iPhone, iPad or Mac signed in as {{ current.apple_id }}. Tap Allow, then type the code here.</p>
      <input v-model="code" class="input code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9 ]{6,7}"
        maxlength="7" placeholder="123456" required aria-label="6-digit code" />
      <button class="btn primary" type="submit" :disabled="busy">{{ busy ? "Sending…" : "Verify" }}</button>
    </form>

    <!-- 4. connected -->
    <div v-else-if="step === 'done'" class="state">
      <div class="icon ok" aria-hidden="true">✓</div>
      <h3>{{ current.name }}'s iCloud is connected</h3>
      <p class="muted">Keepsake archives photos older than {{ Math.round((current.keep_days || 365) / 30) }} months every month.
        Nothing is removed from iCloud until you turn that on.</p>
      <div class="row center">
        <button class="btn primary" @click="archiveNow">Start the first archive now</button>
        <button class="btn ghost" @click="emit('done', current)">Later</button>
      </div>
    </div>

    <!-- failed -->
    <div v-else class="state">
      <div class="icon bad" aria-hidden="true">!</div>
      <h3>Couldn't connect</h3>
      <p class="muted">{{ current.message || "Something went wrong talking to Apple." }}</p>
      <div class="row center">
        <button class="btn primary" @click="tryAgain">Try again</button>
        <button class="btn ghost" @click="emit('cancel')">Close</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.row { display: flex; flex-wrap: wrap; gap: 8px; }
.row.center { justify-content: center; }
.fine { font-size: 12px; margin: -4px 0 16px; }
.state { text-align: center; padding: 12px 0; display: grid; justify-items: center; gap: 4px; }
.state h3 { font-family: var(--font-display); font-size: 20px; margin: 8px 0 0; }
.state p { max-width: 420px; margin: 0 0 12px; }
.icon { font-size: 34px; width: 64px; height: 64px; display: grid; place-items: center; border-radius: 50%; background: var(--surface-2); }
.icon.ok { color: #fff; background: #2f8f5b; font-weight: 700; }
.icon.bad { color: #fff; background: var(--danger); font-weight: 700; }
.code { max-width: 220px; text-align: center; font-size: 26px; letter-spacing: 0.3em; margin-bottom: 10px; }
.spinner { width: 44px; height: 44px; border-radius: 50%; border: 4px solid var(--surface-2); border-top-color: var(--accent); animation: spin 0.9s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .spinner { animation-duration: 3s; } }
</style>
