#!/usr/bin/env bash
# Keepsake archiver: one iCloud account per run. Started by the web app ("Connect" / "Archive now")
# or by the monthly schedule. Progress and results are written to the account record, which the web
# app shows; failures also trigger an email alert.
#
# MODE=link     Sign in to iCloud. If Apple asks for a 2FA code, the account switches to "needs_code",
#               the website asks you for the code, and this job types it in. The session is saved to S3.
# MODE=archive  0. Restore the iCloud session from S3 and check it still works (no 2FA needed).
#               1. Plan: mark files already in S3 as placeholders, list what's left to archive (gives the
#                  progress total), and split it into batches of months that fit on the task's disk.
#               2. Per batch: download, upload to S3 (Deep Archive by default), verify every file by size + MD5,
#                  make previews + open-source analysis (scenes, faces), then free the disk (placeholders).
#               3. Safety check over everything: nothing old in iCloud may be missing. Then delete the old
#                  items from iCloud (only if DELETE_FROM_ICLOUD=true; otherwise a dry run).
#               4. Recent photos (previews only), manifest, save the refreshed session.
# Deleted items go to iCloud "Recently Deleted" for 30 days, which is an extra safety net.

set -Eeuo pipefail

log()  { printf '%s [%s] %s\n' "$(date -u +%FT%TZ)" "${ACCOUNT_ID:-?}" "$*"; }
LAST_ERROR=""
die()  { local code=$1; shift; LAST_ERROR="$*"; log "ERROR: $*"; exit "$code"; }

# ---------- configuration ----------
: "${HOUSEHOLD_ID:?set HOUSEHOLD_ID}"
: "${ACCOUNT_ID:?set ACCOUNT_ID}"
: "${ICLOUD_USERNAME:?set ICLOUD_USERNAME (Apple ID email)}"
: "${ARCHIVE_BUCKET:?set ARCHIVE_BUCKET}"
: "${STATE_BUCKET:?set STATE_BUCKET}"
: "${TABLE:?set TABLE}"
MODE="${MODE:-archive}"
AWS_REGION="${AWS_REGION:-ap-southeast-2}"
KEEP_DAYS="${KEEP_DAYS:-365}"
STORAGE_CLASS="${STORAGE_CLASS:-DEEP_ARCHIVE}"
DELETE_FROM_ICLOUD="${DELETE_FROM_ICLOUD:-false}"
ICLOUD_LIBRARY="${ICLOUD_LIBRARY:-PrimarySync}"
ARCHIVE_FROM="${ARCHIVE_FROM:-}"          # optional ISO date: only handle items created on/after this (for batching)
STAGING="${STAGING_DIR:-$HOME/staging}"
COOKIES="$HOME/cookies"
PREFIX="households/${HOUSEHOLD_ID}/${ACCOUNT_ID}"
export AWS_REGION

# Status shown in the web app. Never fatal: archiving matters more than the status line.
st_set() { state.py set "$@" >/dev/null 2>&1 || log "WARN: couldn't update status"; }
st_session() { state.py session "$COOKIES" >/dev/null 2>&1 || log "WARN: couldn't record when the iCloud session expires"; }
st_run() { state.py run "$@" >/dev/null 2>&1 || log "WARN: couldn't update run status"; }

if ! [[ "$KEEP_DAYS" =~ ^[0-9]+$ ]] || (( KEEP_DAYS < 30 )); then
  die 1 "KEEP_DAYS must be a whole number >= 30"
fi
ICLOUD_PASSWORD="${ICLOUD_PASSWORD:-$(state.py password)}" || die 1 "couldn't read the iCloud password"

# rclone S3 remote configured purely from env; credentials come from the ECS task role.
export RCLONE_CONFIG_S3_TYPE=s3
export RCLONE_CONFIG_S3_PROVIDER=AWS
export RCLONE_CONFIG_S3_ENV_AUTH=true
export RCLONE_CONFIG_S3_REGION="$AWS_REGION"
export RCLONE_CONFIG_S3_SERVER_SIDE_ENCRYPTION=AES256
export RCLONE_CONFIG_S3_NO_CHECK_BUCKET=true

COOKIE_REMOTE="s3:${STATE_BUCKET}/cookies/${HOUSEHOLD_ID}/${ACCOUNT_ID}"
DEST="s3:${ARCHIVE_BUCKET}/${PREFIX}/photos"
mkdir -p "$STAGING" "$COOKIES"
chmod 700 "$COOKIES"

# Everything before the first --username is a global/default option.
BASE=(icloudpd --log-level info --no-progress-bar --domain com
      --password-provider parameter --mfa-provider console
      --username "$ICLOUD_USERNAME" --password "$ICLOUD_PASSWORD"
      --cookie-directory "$COOKIES" --library "$ICLOUD_LIBRARY")

# Run icloudpd non-interactively. icloudpd sometimes logs a fatal error but still exits 0,
# so also fail on known fatal messages. Its output is kept in $ICLOUD_OUT for later checks.
ICLOUD_OUT="$HOME/icloudpd-last.log"
icloud() {
  # Tag icloudpd's lines with the account so `make logs A=<account>` shows them (the saved copy stays untagged)
  "${BASE[@]}" "$@" </dev/null 2>&1 | tee "$ICLOUD_OUT" | sed -u "s/^/[${ACCOUNT_ID}] /" || return $?
  if grep -qE 'AUTHENTICATION_FAILED|setup is not complete|authentication is required|Invalid email/password|Traceback' "$ICLOUD_OUT"; then
    return 90
  fi
}

save_cookies() { rclone copy "$COOKIES" "$COOKIE_REMOTE" --s3-storage-class STANDARD -q || log "WARN: could not save session cookie"; }

explain_failure() {  # turn icloudpd output into a sentence for the web app
  local f=$1
  if grep -qi "setup is not complete" "$f"; then
    echo "Apple says iCloud setup isn't finished. Sign in at icloud.com once; if Advanced Data Protection is on, turn on 'Access iCloud Data on the Web'. Then try again."
  elif grep -qiE "Invalid email/password|password is incorrect|Invalid password" "$f"; then
    echo "Apple didn't accept that Apple ID or password."
  elif grep -qiE "Failed to verify|Invalid verification code|code (was )?(invalid|incorrect)" "$f"; then
    echo "That code didn't work. Try connecting again and use the newest code."
  else
    echo "Couldn't connect to iCloud. Try again in a few minutes."
  fi
}

# ---------- MODE=link: sign in, with the 2FA code typed into the website ----------
if [[ "$MODE" == "link" ]]; then
  log "Connecting iCloud for $ICLOUD_USERNAME"
  st_set status=linking "message=Contacting Apple…"
  LINK_LOG="$HOME/link.log"; FIFO="$HOME/mfa.fifo"; RC_FILE="$HOME/link.rc"
  rm -f "$LINK_LOG" "$FIFO" "$RC_FILE"; mkfifo "$FIFO"; : > "$LINK_LOG"
  ( rc=0; "${BASE[@]}" --auth-only < "$FIFO" > "$LINK_LOG" 2>&1 || rc=$?; echo "$rc" > "$RC_FILE" ) &
  LINK_PID=$!
  stop_link() { pkill -P "$LINK_PID" 2>/dev/null || true; kill "$LINK_PID" 2>/dev/null || true; }
  exec 3>"$FIFO"                     # keep the code pipe open until we have something to type
  asked=0; deadline=$(( $(date +%s) + 900 ))
  while [[ ! -s "$RC_FILE" ]]; do
    if (( ! asked )) && grep -qiE 'Two-factor authentication is required|Two-step authentication is required' "$LINK_LOG"; then
      asked=1
      log "Apple sent a code to the trusted devices; waiting for it in the website"
      st_set status=needs_code "message=Enter the 6-digit code shown on your Apple device"
      if ! code="$(state.py wait-code 600)"; then
        stop_link
        st_set status=failed "message=Timed out waiting for the code. Try connecting again."
        die 1 "no code entered within 10 minutes"
      fi
      st_set status=verifying "message=Checking the code…"
      printf '%s\n' "$code" >&3
    fi
    (( $(date +%s) < deadline )) || { stop_link; st_set status=failed "message=Apple took too long to respond. Try again."; die 1 "link timed out"; }
    sleep 2
  done
  exec 3>&-
  wait "$LINK_PID" || true
  grep -v -i password "$LINK_LOG" || true
  rc="$(cat "$RC_FILE")"
  if [[ "$rc" == 0 ]] && ! grep -qE 'AUTHENTICATION_FAILED|setup is not complete|Invalid email/password|Traceback' "$LINK_LOG"; then
    save_cookies
    st_set status=linked "message=Connected" "linked_at=$(date +%s)"
    st_session
    log "Connected. Monthly archiving is on for this account."
    exit 0
  fi
  msg="$(explain_failure "$LINK_LOG")"
  st_set status=failed "message=$msg"
  die 1 "$msg"
fi

# ---------- MODE=archive ----------
file_count=0
FINAL_MSG=""
on_exit() {
  local code=${1:-$?}
  if (( code == 0 )); then
    st_run state=ok "finished=$(date +%s)" exit_code=0 "files=$file_count" "message=${FINAL_MSG:-Done}"
  else
    st_run state=failed "finished=$(date +%s)" "exit_code=$code" "files=$file_count" "message=${LAST_ERROR:-Failed, see logs}"
    if (( code == 2 )); then st_set status=needs_reconnect "message=Apple wants you to sign in again. Tap Reconnect."; fi
  fi
  return 0
}
trap 'rc=$?; on_exit "$rc"; exit "$rc"' EXIT   # exit codes matter: alert emails explain them
st_run state=running "started=$(date +%s)" "message=Starting"

# ---------- phase 0: session ----------
log "Restoring iCloud session"
rclone copy "$COOKIE_REMOTE" "$COOKIES" -q || true
if ! timeout 300 "${BASE[@]}" --auth-only </dev/null; then
  die 2 "Apple wants you to sign in again (the saved iCloud session expired). Open Keepsake > iCloud accounts > Reconnect."
fi
save_cookies
st_session

PREVIEWS_VERSION=2               # bump when archived items should get new previews (2 = playable video previews)
BATCH_UNITS="${BATCH_UNITS:-6000}" # ~photos per batch (a video counts as 25): keeps a batch well under the disk size
CUTOFF="$(date -u -d "-${KEEP_DAYS} days" +%Y-%m-%d)"
OPTS=(--folder-structure '{:%Y/%m}' --size original --size adjusted --live-photo-size original
      --file-match-policy name-size-dedup-with-suffix)
FILTER=(--directory "$STAGING" "${OPTS[@]}" --skip-created-after "$CUTOFF")
[[ -n "$ARCHIVE_FROM" ]] && FILTER+=(--skip-created-before "$ARCHIVE_FROM")
PLACEHOLDERS="$HOME/placeholders.list"   # files in $STAGING that are placeholders (never real data)
MANIFEST="$HOME/manifest.tsv"
: > "$PLACEHOLDERS"; : > "$MANIFEST"
archived_bytes=0
total=0
MONITOR_PID=""
stop_monitor() { [[ -n "$MONITOR_PID" ]] && kill "$MONITOR_PID" 2>/dev/null; MONITOR_PID=""; return 0; }
trap 'rc=$?; stop_monitor; on_exit "$rc"; exit "$rc"' EXIT

human() { numfmt --to=iec --suffix=B "$1" 2>/dev/null || echo "$1 bytes"; }
progress() {  # progress <done> <message>
  st_run "progress_done=$1" "progress_total=$total" "message=$2"
}

# ---------- recent photos: previews only (they stay in iCloud and aren't archived yet) ----------
# So the app shows the whole library, not just archived photos. Only photos added since the last run
# are fetched (RECENT_SINCE, kept on the account record). Problems here never fail the archive run.
preview_recent() {
  [[ "${PREVIEW_RECENT:-true}" == "true" ]] || return 0
  local since="${RECENT_SINCE:-$CUTOFF}" recent="$HOME/recent" out="$HOME/recent-out" n sub
  [[ "$since" < "$CUTOFF" ]] && since="$CUTOFF"
  since="$(date -u -d "$since -2 days" +%Y-%m-%d)"   # small overlap; already-indexed photos are skipped
  log "Previewing recent photos (created since $since) for the app"
  st_run "message=Adding recent photos to the app"
  rm -rf "$recent" "$out"; mkdir -p "$recent"
  if ! icloud --directory "$recent" "${OPTS[@]}" --skip-created-before "$since" >/dev/null; then
    log "WARN: couldn't download recent photos; they'll be added next run"; return 0
  fi
  n=$(find "$recent" -type f | wc -l)
  if (( n > 0 )); then
    RECENT=true make_previews.py "$recent" "$out" "$HOUSEHOLD_ID" "$ACCOUNT_ID" || { log "WARN: recent previews failed"; return 0; }
    for sub in previews thumbs videos items; do
      [[ -d "$out/$sub" ]] || continue
      rclone copy "$out/$sub" "s3:${ARCHIVE_BUCKET}/${PREFIX}/$sub" --s3-storage-class STANDARD --checksum --transfers 16 -q \
        || { log "WARN: recent preview upload failed"; return 0; }
    done
  fi
  st_set "recent_synced=$(date -u +%Y-%m-%d)"
  log "Recent photos in the app: $n files checked"
  rm -rf "$recent" "$out"
}

# ---------- phase 1: plan ----------
# Files already archived become placeholders, so only new ones are downloaded. After a previews upgrade,
# everything is downloaded once more so every item gets the new previews; that pass records how far it
# got (UPGRADE_THROUGH), so a retry carries on instead of starting again.
UPGRADING=false
(( ${PREVIEWS_DONE:-0} >= PREVIEWS_VERSION )) || UPGRADING=true
if staging.py sparse-ok "$STAGING" && { ! $UPGRADING || [[ -n "${UPGRADE_THROUGH:-}" ]]; }; then
  log "Checking what's already in the archive${UPGRADE_THROUGH:+ (previews upgraded up to $UPGRADE_THROUGH)}"
  st_run "message=Checking what's already archived"
  if rclone lsf -R --files-only --format sp --separator $'\t' "$DEST" > "$HOME/archived.tsv"; then
    if $UPGRADING; then
      n="$(staging.py placeholders "$HOME/archived.tsv" "$STAGING" "$PLACEHOLDERS" "$UPGRADE_THROUGH")"
    else
      n="$(staging.py placeholders "$HOME/archived.tsv" "$STAGING" "$PLACEHOLDERS")"
    fi
    log "Already archived: $n files"
  else
    log "WARN: couldn't list the archive; downloading everything this run"
    rm -rf "$STAGING"; mkdir -p "$STAGING"; : > "$PLACEHOLDERS"
  fi
else
  log "Downloading everything once (new previews for archived items)"
fi

log "Listing photos & videos created before $CUTOFF${ARCHIVE_FROM:+ (and on/after $ARCHIVE_FROM)} that aren't archived yet"
st_run "message=Listing photos older than $CUTOFF"
icloud "${FILTER[@]}" --only-print-filenames >/dev/null || die 3 "couldn't list the iCloud library (see the icloudpd errors above). Nothing was deleted."
cp "$ICLOUD_OUT" "$HOME/plan.log"
mapfile -t BATCHES < <(staging.py plan "$HOME/plan.log" "$STAGING" "$BATCH_UNITS" "$ARCHIVE_FROM" "$CUTOFF")
(( ${#BATCHES[@]} > 0 )) && [[ "${BATCHES[-1]}" == total\ * ]] || die 3 "couldn't plan the batches. Nothing was deleted."
total="${BATCHES[-1]#total }"; unset 'BATCHES[-1]'
log "To archive: $total files in ${#BATCHES[@]} batch(es)"

# ---------- phase 2: archive batch by batch ----------
upload_and_verify() {  # <dir>
  rclone copy "$1" "$DEST" --s3-storage-class "$STORAGE_CLASS" --checksum \
    --transfers 8 --s3-upload-concurrency 4 --stats 2m --stats-one-line --stats-log-level NOTICE
  rclone check "$1" "$DEST" --one-way || die 4 "verification failed: some files are missing or differ in S3. Nothing was deleted."
}

# Small JPEGs/MP4s (Standard storage, viewable instantly) + item metadata. Uploading items/*.item.json
# triggers search indexing (faces + scene embeddings). Runs before deletion, so items are never
# removed from iCloud without a preview.
make_and_upload_previews() {  # <dir>
  [[ "${PREVIEWS_ENABLED:-true}" == "true" ]] || return 0
  local out="$HOME/previews-out" sub
  rm -rf "$out"
  make_previews.py "$1" "$out" "$HOUSEHOLD_ID" "$ACCOUNT_ID" || die 7 "preview generation crashed. Nothing was deleted."
  for sub in previews thumbs videos items; do   # items last: indexing needs the previews in place
    [[ -d "$out/$sub" ]] || continue
    rclone copy "$out/$sub" "s3:${ARCHIVE_BUCKET}/${PREFIX}/$sub" --s3-storage-class STANDARD --checksum \
      --transfers 16 --stats 2m --stats-one-line --stats-log-level NOTICE || die 7 "preview upload failed. Nothing was deleted."
  done
  rm -rf "$out"
}

# Archive one folder of downloaded files, then free its disk space (placeholders stay in $STAGING).
archive_dir() {  # <dir> <label>
  local d=$1 label=$2 n size res
  n=$(find "$d" -type f | wc -l)
  (( n > 0 )) || return 0
  size=$(du -sb "$d" | cut -f1)
  progress "$file_count" "$label: uploading $n files ($(human "$size"))"
  upload_and_verify "$d"
  progress "$file_count" "$label: making previews and analysing photos"
  make_and_upload_previews "$d"
  res="$(staging.py retire "$d" "$STAGING" "$PLACEHOLDERS" "$MANIFEST")"
  file_count=$(( file_count + ${res% *} )); archived_bytes=$(( archived_bytes + ${res#* } ))
  progress "$file_count" "$label: done"
  log "$label: archived and verified $n files ($(human "$size"))"
}

i=0
for b in "${BATCHES[@]}"; do
  read -r from to count <<< "$b"
  i=$(( i + 1 )); label="Batch $i of ${#BATCHES[@]}"
  BATCH="$HOME/batch"; rm -rf "$BATCH"
  log "$label: $count files created $from .. $to"
  # Download into $STAGING so icloudpd skips files that are already archived (placeholders), then move the
  # new files into their own folder to upload.
  touch "$HOME/.batch-start"
  ( while sleep 30; do   # live progress while icloudpd downloads
      got=$(find "$STAGING" -type f -newer "$HOME/.batch-start" ! -name '*.part' | wc -l)
      progress "$(( file_count + got ))" "$label: downloading from iCloud"
    done ) &
  MONITOR_PID=$!
  icloud --directory "$STAGING" "${OPTS[@]}" --skip-created-before "$from" --skip-created-after "$to" \
    || { stop_monitor; die 3 "download failed in $label (see the icloudpd errors above). Nothing was deleted."; }
  stop_monitor
  staging.py collect "$STAGING" "$PLACEHOLDERS" "$BATCH" >/dev/null
  archive_dir "$BATCH" "$label"
  if $UPGRADING; then st_set "upgrade_through=$to"; fi
done

# ---------- phase 3: safety check + delete ----------
# --only-print-filenames lists old iCloud items that are NOT in staging (real files or placeholders). It must be
# empty before deleting, because icloudpd's --keep-icloud-recent-days deletes old items even if their download failed.
progress "$file_count" "Checking everything is archived"
if (( total > 0 )); then   # otherwise the plan's listing just showed nothing is missing
  icloud "${FILTER[@]}" --only-print-filenames >/dev/null || die 5 "safety check could not run. Nothing was deleted."
else
  cp "$HOME/plan.log" "$ICLOUD_OUT"
fi
missing=$(grep -c "^${STAGING}/" "$ICLOUD_OUT" || true)
if (( missing > 0 )); then
  grep "^${STAGING}/" "$ICLOUD_OUT" | head -n 20 || true
  die 5 "$missing old item(s) in iCloud aren't archived yet. Skipping deletion this run; nothing was deleted."
fi
log "Safety check passed: every photo and video older than $CUTOFF is archived"

if [[ "$DELETE_FROM_ICLOUD" == "true" ]]; then
  log "Deleting archived items (older than $KEEP_DAYS days) from iCloud -> Recently Deleted"
  progress "$file_count" "Freeing up iCloud space"
  icloud "${FILTER[@]}" --keep-icloud-recent-days "$KEEP_DAYS" || die 6 "delete phase failed"
  # Anything that appeared between the safety check and the delete was downloaded by that pass: archive it too.
  EXTRA="$HOME/extra"; rm -rf "$EXTRA"
  if (( $(staging.py collect "$STAGING" "$PLACEHOLDERS" "$EXTRA") > 0 )); then archive_dir "$EXTRA" "Late arrivals"; fi
  deleted=$(grep -ci "deleted" "$ICLOUD_OUT" || true)
  FINAL_MSG="Removed old photos from iCloud (they're in Recently Deleted for 30 days)"
  log "Deleted ~$deleted item(s). Space is freed after Recently Deleted is emptied (automatic after 30 days, or empty it manually)."
else
  log "DRY RUN (DELETE_FROM_ICLOUD=false). Items that WOULD be deleted:"
  icloud "${FILTER[@]}" --keep-icloud-recent-days "$KEEP_DAYS" --dry-run >/dev/null || die 6 "dry-run delete check failed"
  grep -i delet "$ICLOUD_OUT" | tail -n 20 || true
  log "$(grep -ci delet "$ICLOUD_OUT" || true) item(s) would be deleted."
  FINAL_MSG="Nothing removed from iCloud yet (turn on 'Free up iCloud space' when you're happy)"
  log "Nothing was deleted. When you're happy with the archive, turn on 'Free up iCloud space' for this account in the web app."
fi

if (( file_count > 0 )); then
  FINAL_MSG="Archived $file_count new files ($(human "$archived_bytes")). $FINAL_MSG"
else
  FINAL_MSG="Nothing new to archive. $FINAL_MSG"
fi

# ---------- phase 4: recent photos, manifest + session ----------
preview_recent
if [[ -s "$MANIFEST" ]]; then
  manifest="manifest-$(date -u +%Y%m%dT%H%M%SZ).tsv"
  rclone copyto "$MANIFEST" "s3:${STATE_BUCKET}/manifests/${HOUSEHOLD_ID}/${ACCOUNT_ID}/${manifest}" -q || log "WARN: couldn't save the manifest"
fi
st_set "previews_version=$PREVIEWS_VERSION"
save_cookies
st_session
log "Run complete. $FINAL_MSG"
