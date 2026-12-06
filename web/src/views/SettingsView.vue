<script setup>
// Settings: your account; for admins, the family name, iCloud accounts and who can sign in.
import { onBeforeUnmount, ref, watch } from "vue";
import AccountCard from "@/components/settings/AccountCard.vue";
import AccountLinker from "@/components/settings/AccountLinker.vue";
import InstallCard from "@/components/settings/InstallCard.vue";
import ModalDialog from "@/components/ui/ModalDialog.vue";
import StorageCard from "@/components/settings/StorageCard.vue";
import { api } from "@/lib/api.js";
import { signOut } from "@/lib/auth.js";
import { refreshSession, session, toast, toastError } from "@/lib/session.js";
import { timeAgo } from "@/lib/time.js";

function signOutEverywhere() {
  if (window.confirm("Sign out of Keepsake on every phone and computer, including this one?")) signOut(true);
}

const accounts = ref([]);
const members = ref([]);
const linking = ref(null); // null | {} (new) | account (reconnect)
const familyName = ref("");
const inviteEmail = ref("");
const inviteRole = ref("member");
const inviting = ref(false);
let refresher = null;

async function loadAccounts() {
  try {
    accounts.value = (await api.accounts()).accounts;
  } catch (err) {
    toastError(err);
  }
  // keep run progress fresh while something is happening
  clearTimeout(refresher);
  if (accounts.value.some((a) => ["starting", "running"].includes(a.last_run?.state))) refresher = setTimeout(loadAccounts, 15000);
}
async function loadMembers() {
  try {
    members.value = (await api.members()).members;
  } catch (err) {
    toastError(err);
  }
}
onBeforeUnmount(() => clearTimeout(refresher));

// session loads asynchronously, so wait until we know whether this user is an admin
watch(() => session.admin, (isAdmin) => {
  familyName.value = session.household.name;
  if (isAdmin) {
    loadAccounts();
    loadMembers();
  }
}, { immediate: true });

async function saveFamilyName() {
  try {
    await api.renameHousehold(familyName.value.trim());
    await refreshSession();
    toast("Saved");
  } catch (err) {
    toastError(err);
  }
}

function linkerDone() {
  linking.value = null;
  loadAccounts();
  refreshSession();
}

async function invite() {
  inviting.value = true;
  try {
    const r = await api.invite(inviteEmail.value.trim(), inviteRole.value);
    toast(r.message);
    inviteEmail.value = "";
    inviteRole.value = "member";
    await loadMembers();
  } catch (err) {
    toastError(err);
  } finally {
    inviting.value = false;
  }
}

async function setRole(m, role) {
  try {
    await api.setRole(m.email, role);
    await loadMembers();
  } catch (err) {
    toastError(err);
  }
}

async function remove(m) {
  if (!window.confirm(`Remove ${m.email}? They won't be able to sign in any more. Photos aren't affected.`)) return;
  try {
    await api.removeMember(m.email);
    toast(`${m.email} removed`);
    await loadMembers();
  } catch (err) {
    toastError(err);
  }
}

const roleLabel = { owner: "Owner", admin: "Admin", member: "Member" };
</script>

<template>
  <main class="page narrow">
    <h1 class="section-title">Settings</h1>

    <section class="card">
      <h2>Your account</h2>
      <p class="muted">Signed in as <b>{{ session.email || "…" }}</b> · {{ roleLabel[session.role] || "" }} of {{ session.household.name }}</p>
      <div class="row-actions">
        <button class="btn" @click="signOut()">Sign out</button>
        <button class="btn ghost" @click="signOutEverywhere">Sign out everywhere</button>
      </div>
      <p class="muted small">Lost a phone, or signed in on someone else's computer? “Sign out everywhere” ends every session, this one too.</p>
    </section>

    <InstallCard />

    <template v-if="session.admin">
      <section class="card">
        <h2>Family name</h2>
        <form class="inline-form" @submit.prevent="saveFamilyName">
          <input v-model="familyName" class="input" maxlength="60" aria-label="Family name" />
          <button class="btn" type="submit">Save</button>
        </form>
      </section>

      <section class="card">
        <div class="head">
          <div>
            <h2>iCloud accounts</h2>
            <p class="muted">Each connected iCloud is archived once a month. Add everyone in the family whose photos you want to keep.</p>
          </div>
          <button class="btn primary small" @click="linking = {}">Add iCloud</button>
        </div>
        <p v-if="!accounts.length" class="muted">No iCloud accounts yet.</p>
        <AccountCard v-for="a in accounts" :key="a.id" :account="a" @changed="loadAccounts" @reconnect="linking = $event" />
      </section>

      <StorageCard />

      <section class="card">
        <h2>Family access</h2>
        <p class="muted">People you invite get an email to create their sign-in. Everyone sees the whole family's photos. Admins can also manage iCloud accounts and invite others.</p>
        <form class="invite" @submit.prevent="invite">
          <input v-model="inviteEmail" class="input grow" type="email" required placeholder="grandma@example.com" aria-label="Email" autocomplete="off" />
          <select v-model="inviteRole" class="input role" aria-label="Role">
            <option value="member">Member</option>
            <option value="admin">Admin</option>
          </select>
          <button class="btn primary" type="submit" :disabled="inviting">{{ inviting ? "Sending…" : "Invite" }}</button>
        </form>
        <ul class="people">
          <li v-for="m in members" :key="m.email">
            <div>
              <b>{{ m.name || m.email }}</b>
              <span class="muted small detail">{{ m.name ? m.email + " · " : "" }}{{ m.status === "active" ? (m.last_seen ? "active " + timeAgo(m.last_seen) : "active") : "invited" }}</span>
            </div>
            <div class="row">
              <span v-if="m.role === 'owner' || m.email === session.email" class="muted small">{{ roleLabel[m.role] }}{{ m.email === session.email ? " (you)" : "" }}</span>
              <template v-else>
                <select class="input role small-select" :value="m.role" :aria-label="`Role for ${m.email}`" @change="setRole(m, $event.target.value)">
                  <option value="member">Member</option>
                  <option value="admin">Admin</option>
                </select>
                <button class="btn small ghost danger" @click="remove(m)">Remove</button>
              </template>
            </div>
          </li>
        </ul>
      </section>
    </template>

    <section v-else class="card">
      <h2>iCloud accounts</h2>
      <ul class="plain">
        <li v-for="a in session.accounts" :key="a.id">{{ a.name }} · <span class="muted">{{ a.status === "linked" ? "connected" : "needs attention" }}</span></li>
      </ul>
      <p class="muted small">Family admins can connect iCloud accounts and invite people.</p>
    </section>

    <ModalDialog v-if="linking" :title="linking.id ? `Reconnect ${linking.name}` : 'Connect an iCloud account'" @close="linkerDone">
      <AccountLinker :account="linking.id ? linking : null" @done="linkerDone" @cancel="linkerDone" />
    </ModalDialog>
  </main>
</template>

<style scoped>
.narrow { max-width: 780px; }
.card { margin-bottom: 16px; }
h2 { font-size: 17px; margin: 0 0 4px; }
.head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 12px; }
.head p { margin: 0; }
.inline-form, .invite { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }
.inline-form .input { flex: 1 1 220px; }
.grow { flex: 1 1 220px; }
.role { width: auto; }
.small-select { padding: 5px 8px; font-size: 13px; }
.people { list-style: none; padding: 0; margin: 14px 0 0; border-top: 1px solid var(--line); }
.people li { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; padding: 10px 0; border-bottom: 1px solid var(--line); }
.row { display: flex; gap: 6px; align-items: center; }
.small { font-size: 13px; }
.detail { margin-left: 6px; }
.head .btn { white-space: nowrap; flex: none; }
.plain { padding-left: 18px; }
.row-actions { display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0 6px; }
</style>
