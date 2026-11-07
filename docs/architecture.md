# Architecture

Keepsake is serverless. Nothing runs between archive runs except Lambdas that wake up when someone uses the web app. Everything belongs to a **household**: a self-hosted Keepsake has one (`home`), and the same model lets a deployment host many (see [hosting.md](hosting.md)).

## Components

| Part | AWS service | Code | Purpose |
|---|---|---|---|
| Web app | S3 + CloudFront (+ a CloudFront Function for page routes) | `web/`, `infra/web.tf` | Vue 3 single-page app; `/api/*` is served on the same domain |
| Sign-in | WorkOS AuthKit (hosted pages) | `api/app/auth.py` | Server-side code flow; Keepsake keeps its own session cookie |
| Web API | API Gateway HTTP API + Lambda | `api/app/api.py` | Photos, search, people, iCloud accounts, family, restore |
| Jobs | the same Lambda | `api/app/jobs.py` | Starts archiver tasks; monthly dispatch |
| Schedule | EventBridge Scheduler | `infra/archiver.tf` | Monthly `{"job":"dispatch"}` to the API Lambda |
| Archiver | ECS Fargate (ARM64, 2 vCPU, 8 GB, up to 200 GB disk), one task definition | `archiver/` | Connect iCloud (2FA hand-off) and archive runs |
| Originals | S3, Deep Archive class, versioned | `infra/storage.tf` | `households/<hh>/<account>/photos/YYYY/MM/<file>` |
| Previews | S3, Standard class | | `…/previews/…jpg` (1600 px), `…/thumbs/…jpg` (480 px) |
| Item metadata | S3 | | `…/items/<id>.item.json`; uploading one triggers indexing |
| Sessions & manifests | S3 (state bucket) | | iCloud session cookies per account, per-run file lists |
| Secrets | SSM Parameter Store (SecureString) | | iCloud password per account; the WorkOS key |
| Indexing queue | SQS + dead-letter queue | `infra/search.tf` | Failed items retry 5×, then park in the DLQ |
| Indexer | Lambda | `api/app/indexer.py` | Stores vectors, groups faces into people, writes DynamoDB |
| Vector search | S3 Vectors: `photos` (768-d), `faces` (512-d) | | Scene search and face matching; every vector carries its household |
| Database | DynamoDB (single table, PITR, TTL) | `api/app/store.py` | Households, members, accounts, sessions, items, people |
| Alerts | SNS email, EventBridge rule, CloudWatch alarms | `infra/alerts.tf` | Failed runs, stuck indexing, Lambda errors |

## Sign-in

1. **Start:** the browser goes to `/api/auth/login`. The API stores a one-time `state` (DynamoDB, 10-minute TTL), sets it in a `__Host-` cookie, and redirects to the WorkOS AuthKit page.
2. **Return:** WorkOS redirects to `/api/auth/callback?code&state`. The API checks the state against the cookie, then exchanges the code using the secret key from SSM to get the user's verified email.
3. **Admission:** the email is let in if it's a member of a household, or an owner from `OWNER_EMAILS` (the default household is created on first sign-in). With `OPEN_SIGNUP`, a new person gets a new household of their own. Anyone else is sent to `/signin?error=no_access`.
4. **Session:** the API creates a `SESSION#<random>` record (30 days, TTL) and a `__Host-keepsake` cookie (HttpOnly, Secure, SameSite=Lax).
5. **Every request:** the API loads the session, then the membership record, so role changes and removals take effect immediately. Requests that change anything must carry `X-Keepsake: 1`, which a cross-site page can't send.

## Connecting iCloud (2FA in the browser)

```
Web app ──POST /api/accounts {name, apple_id, password}──► API ──► SSM (password) + ACCOUNT record (status=linking)
                                                               └──► ECS RunTask (MODE=link)
Archiver: icloudpd --auth-only, stdin = a pipe
   Apple asks for a code ──► state.py set status=needs_code ──► web app (polling) shows the code box
Web app ──POST /api/accounts/{id}/code──► API stores pending_code (status=verifying)
Archiver: state.py wait-code ──► writes the code into icloudpd's pipe ──► success
   ──► session cookies → S3, status=linked ──► web app shows "Connected"
```

Archive runs update `last_run` (state, message, files, exit code) on the account record, which the Settings page shows. When a run finds the Apple session expired (exit code 2), it sets the account to `needs_reconnect`, and the Photos page shows a banner.

## An archive run, step by step

`archiver/archive.sh` with `MODE=archive`:

0. **Session.** Restore the iCloud session and check it works without 2FA. Otherwise exit with code **2**. Record when Apple's trust in the session runs out (`session_expires`, from the `HSA-TRUST` cookie); a daily `check_sessions` job emails a week before.
1. **Plan.** `staging.py` turns the files already in S3 into *placeholders* in the staging folder. These are sparse files with the right size and no data, so icloudpd's name-and-size check skips them. A placeholder is never uploaded, because placeholders are tracked in a list. `icloudpd --only-print-filenames` then lists what's still missing, which gives the progress total. Those files are grouped into batches of whole months under `BATCH_UNITS`, with videos weighing 25.
2. **Per batch.** `icloudpd` downloads that date window (with a day of overlap) into staging. The new files are moved to their own folder, uploaded with `rclone` using the configured storage class, and verified by size and MD5 (exit **4** on mismatch). Previews and analysis follow: `make_previews.py`, then **jina-clip-v1** and **InsightFace** via `analyze.py`, into `items/<id>.item.json` (exit **7** if this crashes). The batch's files then become placeholders, which frees the disk. During the one-off re-download after a previews upgrade, `upgrade_through` records progress so a retry resumes.
3. **Safety check, then delete.** With every real file or placeholder in staging, any old iCloud item that icloudpd would still download means nothing is deleted (exit **5**). Otherwise, if *Free up iCloud space* is on, old items are removed from iCloud and go to Recently Deleted. Anything that appeared in between is archived as a final "late arrivals" batch.
4. **Recent photos.** If the account has *Show recent photos* on, `icloudpd` downloads photos newer than the cut-off (since the last recent sync, minus 2 days of overlap) into a temporary folder. Only previews are made (`RECENT=true`, items marked `archived: false`); the originals are discarded because they're still in iCloud. They're archived properly once they're old enough.
5. **Wrap up.** Save a manifest of the files archived this run and the refreshed session. `state.py run` records the result on the account and as a `RUN#` history row.

Videos and Live Photos get an H.264 MP4 preview (`videos/<path>.mp4`: up to 1280×720 for videos, 720×720 without sound for Live Photos) so they play in any browser.

## How search works

**Indexing.** The indexer stores the scene vector in `photos`, with metadata `household`, `member` (the account), `year` and `type`. Each face vector is compared against `faces`, filtered to the same household. If cosine similarity is at least `FACE_MATCH_THRESHOLD` (0.5), the face joins that person; otherwise it starts a new, unnamed person.

**Searching** (`api/app/query.py`). A query such as *"me and my son in the park 2019"* is split into:

- **People:** names and nicknames; "me" is whoever this user marked as themselves.
- **Year:** `2019`.
- **Videos:** the word "videos".
- **Scene text:** everything left over, here *"in the park"*.

The scene text becomes a vector with the same model. Then:

- **People named:** the results are the photos where *all* of them appear, ranked by how well they match the scene text.
- **No people:** an S3 Vectors query, always filtered to the household, returns the top 100.

## DynamoDB layout (single table)

| pk | sk | What |
|---|---|---|
| `HH#<hh>` | `META` | household (name) |
| `HH#<hh>` | `MEMBER#<email>` | who can sign in, role (owner/admin/member), status |
| `USER#<email>` | `HH#<hh>` | which household an email belongs to |
| `HH#<hh>` | `ACCOUNT#<id>` | iCloud account: Apple ID, status, last_run, keep_days, delete_from_icloud; `gsi2` = `ACCOUNTS` / `<hh>#<id>` |
| `SESSION#<random>` | `META` | browser session (TTL) |
| `AUTH#<state>` | `META` | in-flight sign-in (TTL) |
| `ITEM#<id>` | `META` | a photo/video; `gsi1` = `TL#<hh>#<account>` / `<taken_at>#<id>` (timeline) |
| `PERSON#<pid>` | `META` | a person (face group); `gsi2` = `PEOPLE#<hh>` / `<pid>` |
| `PERSON#<pid>` | `ITEM#<taken_at>#<id>` | photos of this person |
| `PERSON#<pid>` | `FACE#<face_id>` | faces in this group (used when merging) |
| `FACE#<face_id>` | `META` | one face: person, item, box |
| `HH#<hh>` | `RUN#<account>#<started>` | one finished archive run (state, files, message) for **History** |
| `HH#<hh>` | `ALBUM#<id>` | an album: name, count, cover |
| `ALBUM#<id>` | `ITEM#<item>` | a photo in that album |
| `FAV#<hh>#<email>` | `ITEM#<item>` | one person's favourite |

`ITEM#` rows with a GPS position also carry `gsi3pk = GEO#<hh>` / `gsi3sk = <taken_at>#<id>`. `gsi3` is a sparse index that projects only `id, lat, lon, taken_at, member`, so the map loads every location in one cheap query. **On this day** queries `gsi1` per account for today's date in each earlier year, using the browser's time zone.

## Security model

- **Archiver:**
  - Can add objects to the archive, but is explicitly **denied** delete, lifecycle and versioning changes.
  - Can read only iCloud passwords (`/keepsake/accounts/*`).
  - Can update only `HH#…` records in DynamoDB.
- **API:**
  - Reads objects (to make signed links) and starts restores.
  - Writes and deletes iCloud passwords, and reads the WorkOS key.
  - Starts only the archiver task definition, on the Keepsake cluster.
- **Indexer:** reads only `items/*`, and rejects items whose household doesn't match their S3 location.
- **Web:**
  - Photos are 1-hour pre-signed S3 URLs, and buckets block all public access and require HTTPS.
  - CloudFront adds CSP (`default-src 'self'`; images also from the archive bucket), HSTS, `X-Frame-Options: DENY` and `nosniff`.
