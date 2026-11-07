#!/usr/bin/env bash
# Keepsake archiver: one iCloud account per run. Started by the web app ("Connect" / "Archive now")
# or by the monthly schedule. Progress and results are written to the account record, which the web
# app shows; failures also trigger an email alert.
#
# MODE=link     Sign in to iCloud. If Apple asks for a 2FA code, the account switches to "needs_code",
#               the website asks you for the code, and this job types it in. The session is saved to S3.
# MODE=archive  0. Restore the iCloud session from S3 and check it still works (no 2FA needed).
#               1. Download every photo/video created more than KEEP_DAYS ago into local staging.
#               2. Upload to S3 (Deep Archive by default) and verify every file by size + MD5.
#               2b. Previews + open-source analysis (scenes, faces) for the web app's search.
#               3. Safety check: nothing old in iCloud may be missing from staging. Then delete the old
#                  items from iCloud (only if DELETE_FROM_ICLOUD=true; otherwise a dry run).
#               4. Re-verify, write a manifest, save the refreshed session.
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
  "${BASE[@]}" "$@" </dev/null 2>&1 | tee "$ICLOUD_OUT" || return $?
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
  local code=$?
  if (( code == 0 )); then
    st_run state=ok "finished=$(date +%s)" exit_code=0 "files=$file_count" "message=${FINAL_MSG:-Done}"
  else
    st_run state=failed "finished=$(date +%s)" "exit_code=$code" "files=$file_count" "message=${LAST_ERROR:-Failed, see logs}"
    (( code == 2 )) && st_set status=needs_reconnect "message=Apple wants you to sign in again. Tap Reconnect."
  fi
}
trap on_exit EXIT
st_run state=running "started=$(date +%s)" "message=Starting"

# ---------- phase 0: session ----------
log "Restoring iCloud session"
rclone copy "$COOKIE_REMOTE" "$COOKIES" -q || true
if ! timeout 300 "${BASE[@]}" --auth-only </dev/null; then
  die 2 "Apple wants you to sign in again (the saved iCloud session expired). Open Keepsake > iCloud accounts > Reconnect."
fi
save_cookies

CUTOFF="$(date -u -d "-${KEEP_DAYS} days" +%Y-%m-%d)"
FILTER=(--directory "$STAGING" --folder-structure '{:%Y/%m}'
        --size original --size adjusted --live-photo-size original
        --file-match-policy name-size-dedup-with-suffix
        --skip-created-after "$CUTOFF")
[[ -n "$ARCHIVE_FROM" ]] && FILTER+=(--skip-created-before "$ARCHIVE_FROM")
log "Archiving photos & videos created before $CUTOFF${ARCHIVE_FROM:+ (and on/after $ARCHIVE_FROM)} -> $DEST [$STORAGE_CLASS]"
st_run "message=Downloading photos older than $CUTOFF"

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
  if ! icloud --directory "$recent" --folder-structure '{:%Y/%m}' --size original --size adjusted \
       --live-photo-size original --file-match-policy name-size-dedup-with-suffix --skip-created-before "$since" >/dev/null; then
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

# ---------- phase 1: download ----------
icloud "${FILTER[@]}" || die 3 "download phase failed (see the icloudpd errors above). Nothing was deleted."

file_count=$(find "$STAGING" -type f | wc -l)
staged_size=$(du -sh "$STAGING" | cut -f1)
log "Staged $file_count files ($staged_size)"
if (( file_count == 0 )); then
  FINAL_MSG="Nothing older than $KEEP_DAYS days left in iCloud"
  log "$FINAL_MSG."
  preview_recent
  exit 0
fi

# ---------- phase 2: upload + verify ----------
upload_and_verify() {
  rclone copy "$STAGING" "$DEST" --s3-storage-class "$STORAGE_CLASS" --checksum \
    --transfers 8 --s3-upload-concurrency 4 --stats 2m --stats-one-line --stats-log-level NOTICE
  rclone check "$STAGING" "$DEST" --one-way || die 4 "verification failed: some files are missing or differ in S3"
}
log "Uploading to S3"
st_run "message=Uploading $file_count files ($staged_size)"
upload_and_verify
log "Verified: all $file_count files are in S3 with matching size and checksum"

# ---------- phase 2b: previews for the web app ----------
# Small JPEGs (Standard storage, viewable instantly) + item metadata. Uploading items/*.item.json
# triggers search indexing (faces + scene embeddings). Runs before deletion, so items are never
# removed from iCloud without a preview.
PREVIEWS="$HOME/previews-out"
make_and_upload_previews() {
  [[ "${PREVIEWS_ENABLED:-true}" == "true" ]] || return 0
  rm -rf "$PREVIEWS"
  log "Generating previews and analysing photos (scenes + faces)"
  st_run "message=Making previews and analysing photos"
  make_previews.py "$STAGING" "$PREVIEWS" "$HOUSEHOLD_ID" "$ACCOUNT_ID" || die 7 "preview generation crashed. Nothing was deleted."
  local sub
  for sub in previews thumbs videos items; do   # items last: indexing needs the previews in place
    [[ -d "$PREVIEWS/$sub" ]] || continue
    rclone copy "$PREVIEWS/$sub" "s3:${ARCHIVE_BUCKET}/${PREFIX}/$sub" --s3-storage-class STANDARD --checksum \
      --transfers 16 --stats 2m --stats-one-line --stats-log-level NOTICE || die 7 "preview upload failed. Nothing was deleted."
  done
  log "Previews uploaded: $(find "$PREVIEWS/items" -type f 2>/dev/null | wc -l) items"
}
make_and_upload_previews

# ---------- phase 3: safety check + delete ----------
# --only-print-filenames lists old iCloud items that are NOT in staging. Must be empty before deleting,
# because icloudpd's --keep-icloud-recent-days deletes old items even if their download failed.
icloud "${FILTER[@]}" --only-print-filenames >/dev/null || die 5 "safety check could not run. Nothing was deleted."
missing=$(grep -c "^${STAGING}" "$ICLOUD_OUT" || true)
if (( missing > 0 )); then
  die 5 "$missing old item(s) in iCloud were not downloaded. Skipping deletion this run; nothing was deleted."
fi

if [[ "$DELETE_FROM_ICLOUD" == "true" ]]; then
  log "Deleting archived items (older than $KEEP_DAYS days) from iCloud -> Recently Deleted"
  st_run "message=Freeing up iCloud space"
  icloud "${FILTER[@]}" --keep-icloud-recent-days "$KEEP_DAYS" || die 6 "delete phase failed"
  # Anything that appeared between the safety check and the delete was downloaded by that run: archive it too.
  upload_and_verify
  make_and_upload_previews
  FINAL_MSG="Archived $file_count files ($staged_size) and removed them from iCloud (they're in Recently Deleted for 30 days)"
  log "Deleted. Space is freed after Recently Deleted is emptied (automatic after 30 days, or empty it manually)."
else
  log "DRY RUN (DELETE_FROM_ICLOUD=false). Items that WOULD be deleted:"
  icloud "${FILTER[@]}" --keep-icloud-recent-days "$KEEP_DAYS" --dry-run >/dev/null || die 6 "dry-run delete check failed"
  grep -i delet "$ICLOUD_OUT" | tail -n 20 || true
  log "$(grep -ci delet "$ICLOUD_OUT" || true) item(s) would be deleted."
  FINAL_MSG="Archived $file_count files ($staged_size). Nothing removed from iCloud yet (turn on 'Free up iCloud space' when you're happy)"
  log "Nothing was deleted. When you're happy with the archive, turn on 'Free up iCloud space' for this account in the web app."
fi

# ---------- phase 4: recent photos, manifest + session ----------
preview_recent
manifest="manifest-$(date -u +%Y%m%dT%H%M%SZ).tsv"
rclone lsf -R --files-only --format "pst" --separator $'\t' "$STAGING" > "$HOME/$manifest"
rclone copyto "$HOME/$manifest" "s3:${STATE_BUCKET}/manifests/${HOUSEHOLD_ID}/${ACCOUNT_ID}/${manifest}" -q
save_cookies
log "Run complete: $file_count files ($staged_size) archived. Manifest: s3://${STATE_BUCKET}/manifests/${HOUSEHOLD_ID}/${ACCOUNT_ID}/${manifest}"
