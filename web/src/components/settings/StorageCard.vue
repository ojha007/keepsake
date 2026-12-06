<script setup>
// Storage & savings: how much iCloud space Keepsake has freed, what's in the archive, and roughly what it costs.
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { api } from "@/lib/api.js";
import { formatBytes } from "@/lib/format.js";
import { toast, toastError } from "@/lib/session.js";
import { timeAgo } from "@/lib/time.js";

const data = ref(null);
const refreshing = ref(false);
let timer = null;

async function load() {
  try {
    data.value = await api.storage();
  } catch (err) {
    toastError(err);
  }
}
onMounted(load);
onBeforeUnmount(() => clearTimeout(timer));

async function refresh() {
  refreshing.value = true;
  const before = data.value?.updated;
  try {
    toast((await api.refreshStorage()).message);
    // the count runs in the background: check back a few times
    for (const wait of [8000, 15000, 25000, 40000]) {
      await new Promise((r) => { timer = setTimeout(r, wait); });
      await load();
      if (data.value?.updated && data.value.updated !== before) break;
    }
  } catch (err) {
    toastError(err);
  } finally {
    refreshing.value = false;
  }
}

const t = computed(() => data.value?.totals || {});
const couldFree = computed(() => (data.value?.accounts || []).filter((a) => !a.freeing && a.originals_bytes)
  .reduce((n, a) => n + a.originals_bytes, 0));
const usd = (n) => (n < 0.01 && n > 0 ? "under US$0.01" : `US$${n.toFixed(2)}`);
const bill = computed(() => data.value?.bill || null);
const billMonth = computed(() => bill.value
  && new Date(`${bill.value.month}-15`).toLocaleDateString(undefined, { month: "long", year: "numeric" }));
</script>

<template>
  <section class="card">
    <div class="head">
      <div>
        <h2>Storage &amp; savings</h2>
        <p class="muted small">
          <template v-if="data?.updated">Counted {{ timeAgo(data.updated) }}. Updates daily.</template>
          <template v-else-if="data">Not counted yet: it updates daily, or count now.</template>
        </p>
      </div>
      <button class="btn small" :disabled="refreshing" @click="refresh">{{ refreshing ? "Counting…" : "Count now" }}</button>
    </div>

    <p v-if="!data" class="muted">Loading…</p>
    <template v-else>
      <div class="stats">
        <div class="stat hero">
          <span class="label">Freed from iCloud</span>
          <b>{{ t.freed_bytes ? formatBytes(t.freed_bytes) : "0 GB" }}</b>
          <span v-if="couldFree" class="note">Turn on <i>Free up iCloud space</i> to free about {{ formatBytes(couldFree) }} more.</span>
          <span v-else-if="t.freed_bytes" class="note">Space returns to your iCloud plan once Recently Deleted is emptied (30 days).</span>
        </div>
        <div class="stat">
          <span class="label">Originals archived</span>
          <b>{{ formatBytes(t.originals_bytes) || "0 GB" }}</b>
          <span class="note">{{ (t.originals_files || 0).toLocaleString() }} files in deep storage</span>
        </div>
        <div class="stat">
          <span class="label">Previews &amp; videos</span>
          <b>{{ formatBytes(t.previews_bytes) || "0 GB" }}</b>
          <span class="note">for browsing in the app</span>
        </div>
        <div class="stat">
          <span class="label">Storage cost</span>
          <b>{{ usd(data.monthly_storage_usd) }}</b>
          <span class="note">a month, estimated</span>
        </div>
      </div>

      <table v-if="data.accounts.length > 1" class="per">
        <thead><tr><th>iCloud</th><th>Archived</th><th>Freed</th></tr></thead>
        <tbody>
          <tr v-for="a in data.accounts" :key="a.id">
            <td>{{ a.name }}</td>
            <td>{{ formatBytes(a.originals_bytes) || "–" }}</td>
            <td>{{ a.freeing ? formatBytes(a.freed_bytes) || "after the next run" : "off" }}</td>
          </tr>
        </tbody>
      </table>

      <div v-if="bill" class="bill">
        <div class="bill-head">
          <span class="label">AWS bill for {{ billMonth }}</span>
          <b>{{ bill.unit === "USD" ? usd(bill.total) : `${bill.total.toFixed(2)} ${bill.unit}` }}</b>
        </div>
        <ul>
          <li v-for="l in bill.lines" :key="l.service"><span>{{ l.service }}</span><span>{{ usd(l.usd) }}</span></li>
        </ul>
        <p class="note">The whole AWS account, as charged. The month you first archive a big library costs the most
          (every photo is uploaded and analysed once); after that it's mostly storage.</p>
      </div>

      <p class="muted small fine">Estimate: deep storage about US${{ data.prices.archive_gb }}/GB and previews US${{ data.prices.standard_gb }}/GB a month,
        plus a few cents for running Keepsake. Your full bill, including other AWS use, is in the
        <a href="https://console.aws.amazon.com/billing/home#/bills" target="_blank" rel="noopener">AWS billing console</a>;
        a budget alert emails you if it goes over.</p>
    </template>
  </section>
</template>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; }
.head h2 { margin-bottom: 2px; }
.head .btn { white-space: nowrap; flex: none; }
.small { font-size: 13px; }
.stats { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; margin: 12px 0; }
@media (min-width: 560px) { .stats { grid-template-columns: 1.4fr 1fr 1fr 1fr; } }
.stat { background: var(--surface-2); border-radius: 14px; padding: 12px; display: grid; gap: 2px; align-content: start; }
.stat.hero { grid-column: 1 / -1; background: color-mix(in srgb, var(--accent) 12%, var(--surface-2)); }
@media (min-width: 560px) { .stat.hero { grid-column: auto; } }
.label { font-size: 12px; color: var(--muted); font-weight: 600; }
.stat b { font-size: 22px; font-family: var(--font-display); }
.stat.hero b { font-size: 28px; color: var(--accent); }
.stat.hero .label { color: var(--text); opacity: 0.85; }
.note { font-size: 12px; color: var(--muted); }
.per { width: 100%; border-collapse: collapse; font-size: 14px; margin: 4px 0 10px; }
.per th { text-align: left; font-size: 12px; color: var(--muted); font-weight: 600; padding: 4px 0; }
.per td { padding: 6px 0; border-top: 1px solid var(--line); }
.fine { margin: 8px 0 0; }
.bill { border: 1px solid var(--line); border-radius: 14px; padding: 12px; margin: 4px 0 10px; }
.bill-head { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }
.bill-head b { font-size: 20px; font-family: var(--font-display); }
.bill ul { list-style: none; padding: 0; margin: 8px 0; font-size: 14px; }
.bill li { display: flex; justify-content: space-between; padding: 4px 0; border-top: 1px solid var(--line); }
.bill li span:last-child { font-variant-numeric: tabular-nums; }
</style>
