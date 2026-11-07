# Operations runbook

Most day-to-day work happens in the web app under **Settings**. This page covers alerts, recovery, and the jobs that need the command line.

## Alert emails

| Alert | What it means | What to do |
|---|---|---|
| Archive run failed, **exit code 2** | Apple wants that iCloud account to sign in again (about every 2 months) | **Settings → iCloud accounts → Reconnect**, then type the code from the phone. The Photos page also shows a banner. |
| **"Keepsake: reconnect … iCloud soon"** | Apple's sign-in for that account runs out within a week (it lasts about 2 months) | **Settings → iCloud accounts → Reconnect** and type the code from the phone. The Photos page shows a banner too. If you miss it, archiving just pauses until you reconnect. |
| Exit code **3** | Listing or downloading from iCloud failed | Often temporary; the next run retries. The account card shows the message. "iCloud setup is not complete" means: sign in at icloud.com once, and if Advanced Data Protection is on, enable **Access iCloud Data on the Web**. |
| Exit code **4** | A file in S3 didn't match its download | Nothing was deleted. **Archive now** again; if it repeats, check `make logs A=<account>`. |
| Exit code **5** | Some old items in iCloud weren't downloaded | Nothing was deleted. Usually clears up on the next run. |
| Exit code **6** | Removing photos from iCloud failed | Check the logs. Items already removed are in iCloud's Recently Deleted. |
| Exit code **7** | Previews/analysis crashed | Nothing was deleted. Check the logs. |
| `keepsake-index-stuck` | Some photos failed to index 5 times | `make logs-indexer` to see why. After fixing, run `make retry`. |
| `keepsake-api-errors` / `keepsake-indexer-errors` | A Lambda is failing repeatedly | `make logs-api` or `make logs-indexer` |
| **AWS Budgets** | Spend reached 85% of `monthly_budget_usd`, or the forecast is over it | AWS console → Billing → Bills to see which service. A first big archive run costs more than later months. |

Each account's past runs (when, how long, what happened) are under **Settings → iCloud accounts → History**.

## Connecting iCloud: what happens

1. In **Settings → iCloud accounts → Add iCloud**, you enter a name, Apple ID and password. The password is stored encrypted (SSM), and Keepsake starts an archiver task in *link* mode. It takes about a minute to start.
2. The task signs in to Apple. If Apple asks for a code, the account switches to **Waiting for code**, and the web app shows a code box.
3. You type the 6-digit code from your iPhone. The task passes it to Apple, saves the trusted session to S3, and marks the account **Connected**.

If it fails, the card says why. The common causes are a wrong password, an old code, or iCloud web access being off.

## How big libraries are handled

Each run first lists what's still to archive. Photos already in the archive are skipped, so a monthly run only downloads new ones. The rest is split into batches of months that fit comfortably on the archiver's 200 GB disk. Videos count 25 times a photo, and `BATCH_UNITS`, about 6,000 photos per batch, sets the size. Each batch is downloaded, uploaded, verified and given previews, and then its disk space is freed before the next batch starts. The account card shows a progress bar ("3,214 of 41,380 files").

If a run stops partway, everything finished so far stays archived, and the next run carries on from there. Nothing is removed from iCloud until a final check confirms that every old photo is in the archive.

After an upgrade that changes previews (such as playable videos), the next run downloads everything once more to rebuild them. This one-off run takes as long as the first one did.

## Freeing up iCloud space

1. Let the first archive finish. The account card says *Last archive … : Archived N files*.
2. Open a few old photos in the app. The preview should show, and **Originals** should list the files.
3. Turn on **Free up iCloud space** for that account. From the next run on, archived photos older than the "Keep in iCloud" setting are removed from iCloud. They sit in Recently Deleted for 30 days.

## Family access

- **Invite:** Settings → Family access. WorkOS emails them a link to create their sign-in.
- **Roles:**
  - *Owner*: set by `KEEPSAKE_ADMINS`; can't be removed from the app.
  - *Admin*: manages iCloud accounts and people.
  - *Member*: browses, searches and names faces.
- **Removing someone:** they're signed out on their next request.
- **Lost owner access:** make sure your email is in `KEEPSAKE_ADMINS` in `.env`, then run `make deploy`.

## Getting originals back

- **One photo:** open it and tap **Get originals**. It's ready within 12 hours, then downloadable for 7 days.
- **A whole folder** (for example, one month of one account):

```bash
B=$(./keepsake tf output -raw archive_bucket)
P=households/home/amir/photos/2019/06/
./keepsake aws s3api list-objects-v2 --bucket "$B" --prefix "$P" --query 'Contents[].Key' --output text \
  | tr '\t' '\n' | while read -r key; do
      ./keepsake aws s3api restore-object --bucket "$B" --key "$key" \
        --restore-request '{"Days":7,"GlacierJobParameters":{"Tier":"Bulk"}}'
    done
# 12-48 hours later:
./keepsake aws s3 cp "s3://$B/$P" ./restored/ --recursive --force-glacier-transfer
```

## Updating Keepsake

After replacing the project files with a new version, keep your `.env`, `infra/terraform.tfvars` and (if you still have it) `infra/terraform.tfstate`, then run `make deploy`. If an upgrade note says so, run `./keepsake backfill` once afterwards.

Change code or settings, then run `make deploy`. It rebuilds the web app and both images, applies infrastructure changes (you review the plan first), and refreshes the WorkOS key. For smaller changes:

- **Web app only:** `make web`
- **Images only:** `make push-archiver` / `make push-api`

## Backups and important files

- **Terraform state:** Terraform's record of what it created lives in a private, versioned S3 bucket, `keepsake-tfstate-<account id>` (key `keepsake/terraform.tfstate`), with locking. `make deploy` creates the bucket and writes `infra/backend.hcl`. If you had a local `infra/terraform.tfstate`, the first deploy moves it into the bucket and keeps a copy as `infra/terraform.tfstate.pre-s3-backup`; keep that copy somewhere safe until you've seen a successful deploy. Every state change is a new object version, so a bad change can be rolled back from the S3 console.
- **Your settings:** `.env` and `infra/terraform.tfvars`. Keep them with the state; they're needed to update or remove Keepsake.
- **Database:** DynamoDB has point-in-time recovery (35 days). It holds people names, accounts and members.
- **Archive bucket:** versioned, and the archiver can't delete from it.
- **Where personal details live:** in your AWS account. Apple IDs and member emails are in DynamoDB; iCloud passwords and the WorkOS key are in SSM, encrypted.

## Switching WorkOS from Staging to Production

The Staging environment is fine for trying Keepsake out; switch to Production before inviting family.

1. In the WorkOS dashboard, switch the environment picker to **Production** and finish activation if asked.
2. **Redirects:** add the URLs that `make workos` prints (sign-in callback, sign-out redirect, homepage).
3. **API keys:** copy the Production **Client ID** (`client_…`) and **API key** (`sk_live_…`).
4. Put them in `.env` as `KEEPSAKE_WORKOS_CLIENT_ID` and `KEEPSAKE_WORKOS_API_KEY`, then `make deploy`.
5. Everyone signs in again. Staging users don't carry over, but Keepsake identifies people by email, so their access and favourites stay.

## Tuning face grouping

- **Different people in one group:** raise the indexer's `FACE_MATCH_THRESHOLD`, for example to 0.55.
- **One person split into many groups** (common with children over the years): lower it to about 0.45, and use **Same person as…** in People to merge.

Set it under Lambda → `keepsake-indexer` → Configuration → Environment variables. It applies to newly indexed photos.

## Uninstalling

The archive bucket is protected on purpose. To remove everything:

1. **Download anything you want to keep.** Restores take hours.
2. **Empty the archive bucket** in the S3 console ("Empty"). Deep Archive charges a minimum of 180 days per object.
3. **Remove the protection.** In `infra/storage.tf`, delete `prevent_destroy = true`. In `infra/search.tf`, set `deletion_protection_enabled = false` on the DynamoDB table. Then run `make deploy`.
4. **Destroy:** `./keepsake tf destroy`.
5. **Delete the iCloud passwords.** Terraform didn't create them (the app did), so remove them in the SSM console, under Parameter Store, `/keepsake/accounts/…`. Alternatively, remove each account in Settings before destroying.

## Moving from the earlier `icloud-to-s3` setup

Deletion was never turned on there, so everything is still in iCloud. Deploy Keepsake fresh, connect the iCloud accounts in the app, and let the first archive run. Once you're happy, remove the old stack:

1. Empty its archive bucket.
2. Remove `prevent_destroy` from its `terraform/main.tf`.
3. Run `bin/terraform destroy` in the old folder.
