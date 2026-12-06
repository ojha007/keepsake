<script setup>
// One linked iCloud account in Settings: status, last run, and its archiving options.
import { computed, ref } from "vue";
import ActivityLog from "@/components/settings/ActivityLog.vue";
import { api } from "@/lib/api.js";
import { refreshSession, toast, toastError } from "@/lib/session.js";
import { timeAgo } from "@/lib/time.js";

const props = defineProps({ account: { type: Object, required: true } });
const emit = defineEmits(["changed", "reconnect"]);
const busy = ref(false);
const history = ref(null); // null = hidden
const showActivity = ref(false);

async function toggleHistory() {
  if (history.value) {
    history.value = null;
    return;
  }
  try {
    history.value = (await api.runs(props.account.id)).runs;
  } catch (err) {
    toastError(err);
  }
}
const runLine = (r) => {
  const when = new Date((r.started || r.finished) * 1000).toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
  const mins = r.finished && r.started ? Math.max(1, Math.round((r.finished - r.started) / 60)) : null;
  return { when, mins, ok: r.state === "ok", text: r.message || (r.state === "ok" ? "Done" : "Failed") };
};

const STATUS = {
  linked: ["Connected", "ok"],
  needs_reconnect: ["Needs reconnecting", "bad"],
  failed: ["Couldn't connect", "bad"],
  needs_code: ["Waiting for code", "warn"],
  linking: ["Connecting…", "warn"],
  verifying: ["Connecting…", "warn"],
  new: ["Connecting…", "warn"],
};
const status = computed(() => STATUS[props.account.status] || [props.account.status, "warn"]);
const run = computed(() => props.account.last_run || null);
const running = computed(() => ["starting", "running"].includes(run.value?.state));
const progress = computed(() => {
  const r = run.value;
  if (!running.value || !r?.progress_total) return null;
  const done = Math.min(r.progress_done || 0, r.progress_total);
  return { done, total: r.progress_total, pct: Math.round((done / r.progress_total) * 100) };
});
const runText = computed(() => {
  const r = run.value;
  if (!r) return "No archive runs yet";
  if (r.state === "starting") return "Archive starting…";
  if (r.state === "running") return `Archiving now: ${r.message || "working"}`;
  const when = timeAgo(r.finished || r.updated);
  return r.state === "ok" ? `Last archive ${when}: ${r.message || "done"}` : `Last archive failed ${when}: ${r.message || ""}`;
});
// After a failure that usually passes by itself (Apple not answering), Keepsake tries again within a day, up to 3 times
const retryText = computed(() => {
  if (!props.account.will_retry || running.value) return "";
  const n = (props.account.auto_retries || 0) + 1;
  return `Keepsake will try again by itself within a day (try ${n} of 3), or tap Archive now.`;
});

async function update(changes, message) {
  busy.value = true;
  try {
    await api.updateAccount(props.account.id, changes);
    if (message) toast(message);
    emit("changed");
  } catch (err) {
    toastError(err);
  } finally {
    busy.value = false;
  }
}

function toggleDelete(e) {
  const on = e.target.checked;
  if (on && !window.confirm(
    `Free up iCloud space for ${props.account.name}?\n\nAfter each archive run, photos older than ${months.value} months are removed from iCloud ` +
    "(only after they're verified in your archive and have a preview). They stay in iCloud's Recently Deleted for 30 days.")) {
    e.target.checked = false;
    return;
  }
  update({ delete_from_icloud: on }, on ? "iCloud space will be freed after each archive run" : "Photos will stay in iCloud too");
}

// When Apple will ask for a new code (about every 2 months). Shown so reconnecting is never a surprise.
const session = computed(() => {
  const exp = props.account.session_expires;
  if (!exp || props.account.status !== "linked") return null;
  const days = Math.round((exp * 1000 - Date.now()) / 86400000);
  const date = new Date(exp * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });
  if (days <= 0) return { text: "Apple's sign-in has run out. Reconnect to keep archiving.", level: "bad" };
  if (days <= 14) return { text: `Apple's sign-in runs out in ${days} day${days === 1 ? "" : "s"} (${date}). Reconnect now to avoid a gap.`, level: "warn" };
  return { text: `Apple's sign-in is good until about ${date}.`, level: "" };
});

const months = computed(() => Math.round((props.account.keep_days || 365) / 30.4));
const KEEP = [[183, "6 months"], [365, "1 year"], [730, "2 years"], [1095, "3 years"]];

async function runNow() {
  busy.value = true;
  try {
    await api.runAccount(props.account.id);
    toast(`Archiving ${props.account.name}'s iCloud now`);
    emit("changed");
  } catch (err) {
    toastError(err);
  } finally {
    busy.value = false;
  }
}

async function remove() {
  if (!window.confirm(`Stop archiving ${props.account.name}'s iCloud?\n\nPhotos already archived stay in Keepsake. The saved iCloud password is deleted.`)) return;
  try {
    const r = await api.removeAccount(props.account.id);
    toast(r.message);
    await refreshSession();
    emit("changed");
  } catch (err) {
    toastError(err);
  }
}
</script>

<template>
  <article class="acct">
    <header>
      <div>
        <h3>{{ account.name }}</h3>
        <p class="muted small">{{ account.apple_id }}</p>
      </div>
      <span class="badge" :class="status[1]">{{ status[0] }}</span>
    </header>

    <p v-if="account.status !== 'linked' && account.message" class="note">{{ account.message }}</p>
    <p class="small run" :class="{ failed: run?.state === 'failed' }">{{ runText }}</p>
    <p v-if="retryText" class="small retry">{{ retryText }}</p>
    <div v-if="progress" class="progress" role="progressbar" :aria-label="`Archiving ${account.name}`" :aria-valuenow="progress.done" aria-valuemin="0" :aria-valuemax="progress.total">
      <div class="bar"><span :style="{ width: progress.pct + '%' }"></span></div>
      <span class="small muted">{{ progress.done.toLocaleString() }} of {{ progress.total.toLocaleString() }} files · {{ progress.pct }}%</span>
    </div>
    <p v-if="session" class="small session" :class="session.level">{{ session.text }}</p>

    <div class="options">
      <label class="field inline"><span>Keep in iCloud</span>
        <select class="input" :value="account.keep_days" :disabled="busy" @change="update({ keep_days: +$event.target.value }, 'Saved')">
          <option v-for="[days, label] in KEEP" :key="days" :value="days">{{ label }}</option>
          <option v-if="!KEEP.some(([d]) => d === account.keep_days)" :value="account.keep_days">{{ account.keep_days }} days</option>
        </select>
      </label>
      <label class="check"><input type="checkbox" :checked="account.delete_from_icloud" :disabled="busy" @change="toggleDelete" />
        Free up iCloud space (remove photos after they're archived)</label>
      <label class="check"><input type="checkbox" :checked="account.show_recent !== false" :disabled="busy"
        @change="update({ show_recent: $event.target.checked }, $event.target.checked ? 'Recent photos will appear in the app after the next run' : 'Only archived photos will appear')" />
        Show recent photos in the app too (they stay in iCloud until they're old enough to archive)</label>
      <label class="check"><input type="checkbox" :checked="account.paused" :disabled="busy"
        @change="update({ paused: $event.target.checked }, $event.target.checked ? 'Monthly archiving paused' : 'Monthly archiving resumed')" />
        Pause monthly archiving</label>
    </div>

    <div class="actions">
      <button v-if="account.status === 'linked'" class="btn small primary" :disabled="busy || running" @click="runNow">
        {{ running ? "Archiving…" : "Archive now" }}</button>
      <button v-if="account.status !== 'linked' || session?.level" class="btn small primary" @click="emit('reconnect', account)">Reconnect</button>
      <button v-else class="btn small" @click="emit('reconnect', account)">Reconnect</button>
      <button class="btn small ghost" :aria-expanded="showActivity" @click="showActivity = !showActivity">
        {{ showActivity ? "Hide activity" : running ? "Watch live" : "Activity" }}</button>
      <button class="btn small ghost" :aria-expanded="Boolean(history)" @click="toggleHistory">{{ history ? "Hide history" : "History" }}</button>
      <button class="btn small ghost danger" @click="remove">Remove</button>
    </div>

    <ActivityLog v-if="showActivity" :account-id="account.id" />

    <ul v-if="history" class="history">
      <li v-if="!history.length" class="muted">No finished runs yet.</li>
      <li v-for="r in history.map(runLine)" :key="r.when" :class="{ failed: !r.ok }">
        <span class="when">{{ r.when }}<template v-if="r.mins"> · {{ r.mins }} min</template></span>
        <span>{{ r.ok ? "✓" : "✕" }} {{ r.text }}</span>
      </li>
    </ul>
  </article>
</template>

<style scoped>
.acct { border: 1px solid var(--line); border-radius: var(--radius); padding: 14px; background: var(--bg); }
.acct + .acct { margin-top: 10px; }
header { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; }
h3 { margin: 0; font-size: 16px; }
.small { font-size: 13px; margin: 0; }
.badge { font-size: 12px; font-weight: 700; padding: 3px 9px; border-radius: 999px; white-space: nowrap; }
.badge.ok { background: color-mix(in srgb, #2f8f5b 16%, transparent); color: #1f6b43; }
:root[data-theme="dark"] .badge.ok { color: #6fd39b; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) .badge.ok { color: #6fd39b; } }
.badge.warn { background: color-mix(in srgb, #c98a1b 20%, transparent); color: #9a6a12; }
.badge.bad { background: color-mix(in srgb, var(--danger) 16%, transparent); color: var(--danger); }
.note { font-size: 13px; background: var(--surface-2); padding: 8px 10px; border-radius: 10px; margin: 10px 0 0; }
.run { margin-top: 10px; color: var(--muted); }
.run.failed { color: var(--danger); }
.retry { margin-top: 4px; color: var(--muted); }
.progress { display: grid; gap: 4px; margin-top: 8px; }
.progress .bar { height: 6px; border-radius: 999px; background: var(--surface-2); overflow: hidden; }
.progress .bar span { display: block; height: 100%; background: var(--accent); border-radius: inherit; transition: width 0.6s ease; }
.session { margin-top: 6px; color: var(--muted); }
.session.warn { color: #9a6a12; }
.session.bad { color: var(--danger); }
.options { display: grid; gap: 8px; margin: 12px 0; }
.field.inline { display: flex; align-items: center; gap: 10px; margin: 0; }
.field.inline .input { width: auto; padding: 6px 10px; }
.check { font-size: 14px; align-items: flex-start; }
.check input { margin-top: 3px; }
.actions { display: flex; flex-wrap: wrap; gap: 8px; }
.history { list-style: none; padding: 0; margin: 12px 0 0; border-top: 1px solid var(--line); font-size: 13px; }
.history li { display: grid; gap: 2px; padding: 8px 0; border-bottom: 1px solid var(--line); }
.history .when { color: var(--muted); font-size: 12px; }
.history .failed { color: var(--danger); }
</style>
