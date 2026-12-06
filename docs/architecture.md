# Architecture

Keepsake is serverless. Nothing runs between archive runs except Lambdas that wake up when someone uses the web app. Everything belongs to a **household**: a self-hosted Keepsake has one (`home`), and the same model lets a deployment host many (see [hosting.md](hosting.md)).

## Components

| Part | AWS service | Code | Purpose |
|---|---|---|---|
| Web app | S3 + CloudFront (+ a CloudFront Function for page routes) | `web/`, `infra/web.tf` | Vue 3 single-page app; `/api/*` is served on the same domain |
| Sign-in | WorkOS AuthKit (hosted pages) | `api/app/auth.py` | Server-side code flow; Keepsake keeps its own session cookie |
| Web API | API Gateway HTTP API + Lambda | `api/app/api.py` → `web/`, `routes/`, `services/` | Photos, search, people, iCloud accounts, family, restore (see *API code layout*) |
| Background jobs | SQS FIFO `tasks` queue + worker Lambda | `api/app/worker.py`, `background.py`, `infra/queues.tf` | Big hide/delete batches, album clean-up, merging people, storage counts, backfill; in order per household, retried, then a dead-letter queue |
| Erasing | SQS `erase` queue + purge Lambda (own role) | `api/app/purge.py` | The only part allowed to delete from the archive; only photos in Recently Deleted |
| Archiver tasks | the API Lambda | `api/app/jobs.py` | Starts archiver tasks; monthly dispatch |
| Schedule | EventBridge Scheduler | `infra/archiver.tf` | Monthly `{"job":"dispatch"}` to the API Lambda |
| Archiver | ECS Fargate (ARM64, 2 vCPU, 8 GB, up to 200 GB disk), one task definition | `archiver/` | Connect iCloud (2FA hand-off) and archive runs |
| Originals | S3, Deep Archive class, versioned | `infra/storage.tf` | `households/<hh>/<account>/photos/YYYY/MM/<file>` |
| Previews | S3, Standard class | | `…/previews/…jpg` (1600 px), `…/thumbs/…jpg` (480 px) |
| Item metadata | S3 | | `…/items/<id>.item.json`; uploading one triggers indexing |
| Sessions & manifests | S3 (state bucket) | | iCloud session cookies per account, per-run file lists |
| Secrets | SSM Parameter Store (SecureString) | | iCloud password per account; the WorkOS key |
| Indexing queue | SQS + dead-letter queue | `infra/search.tf` | Failed items retry 5×, then park in the DLQ |
| Indexer | Lambda | `api/app/indexer.py` | Stores vectors, groups faces into people, writes DynamoDB |
| Search model | Lambda (`keepsake-search`), pinged every 5 minutes | `api/app/embedder.py`, `store/embeddings.py` | Turns search words into a vector (jina-clip-v1 text side, int8). Its role can only write logs |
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
Archiver (archive.py): pyicloud signs in with the password
   Apple asks for a code ──► status=needs_code ──► web app (polling) shows the code box
Web app ──POST /api/accounts/{id}/code──► API stores pending_code (status=verifying)
Archiver: state.wait_code() ──► pyicloud validate_2fa_code + trust_session ──► success
   ──► session cookies → S3, status=linked ──► web app shows "Connected"
```

Archive runs update `last_run` (state, message, files, exit code) on the account record, which the Settings page shows.
Runs that fail for a reason that usually passes by itself (exit 3: iCloud not answering; exit 5: some downloads failed) are
started again by the daily job, at least 6 hours later and at most 3 times (`jobs.retry_failed`). A run someone stopped
(143) or one that needs Reconnect (2) is left alone. The account card says when a retry is coming. When a run finds the Apple session expired (exit code 2), it sets the account to `needs_reconnect`, and the Photos page shows a banner.

## An archive run, step by step

`archiver/archive.py` with `MODE=archive`. It talks to iCloud through the **pyicloud** library (`icloud/`) and keeps an **archive ledger** (`ledger.py`): one DynamoDB row per iCloud asset, keyed by Apple's asset ID.

1. **Session.** Restore the saved iCloud session; if Apple wants a new 2FA code, exit **2** (Reconnect). Record when Apple's trust runs out (`session_expires`); a daily job emails a week before.
2. **List.** Every asset in the library, with its Apple asset ID, capture date, and each file's exact size: original, edited (`-adjusted`), and a Live Photo's video (`_HEVC.MOV`).
3. **Ledger and adoption.** Load the ledger. Assets archived before the ledger existed (by icloudpd) are *adopted*: matched to their files in S3 by month folder, name stem and exact byte size, and recorded, so nothing is uploaded twice and item IDs (paths) don't change.
4. **Archive what's missing,** oldest first, in batches under `BATCH_GB` (5 GB, so progress is saved every 10–15 minutes; the disk is 200 GB). For each asset:
   - **Download:** stream each file to disk; the size must match Apple's.
   - **Upload:** to S3 with the configured storage class. S3 checks each transfer's checksum and rejects a corrupt upload; then the size is confirmed (exit **4** otherwise). The SHA-256 is kept in the object's metadata and the ledger.
   - **Previews and analysis:** `make_previews.py` gets the exact file groups from the ledger, then **jina-clip-v1** and **InsightFace** via `analyze.py` (exit **7** if this crashes).
   - **Ledger rows** are written after every batch, so a stopped run carries on where it left off.

   A file that won't download is skipped and retried next run (the run ends with exit **5** so you hear about it); a whole batch failing means an iCloud outage (exit **3**). After a previews upgrade, assets are downloaded again for new previews but never re-uploaded.
5. **Recent photos** (if *Show recent photos* is on): previews only (`archived: false`); the planned archive paths are kept on the ledger row, so the photo keeps the same place and Keepsake item when it's archived later.
6. **Free up iCloud space** (if on): assets older than *Keep in iCloud* whose every file is in the ledger, is still in S3 at the right size (checked again just before), and has previews are moved to iCloud's Recently Deleted **one Apple asset ID at a time**. Nothing else is ever removed. Five failures in a row stop the run (exit **6**).
7. **Wrap up.** Assets that have vanished from iCloud (deleted on a phone) are noted (`gone_at`). Ledger totals go on the account for **Storage & savings** (`freed_bytes` is exact). A JSON manifest of the changed ledger rows and the refreshed session go to the state bucket.

`ARCHIVER_ENGINE=icloudpd` (Terraform `archiver_engine`) switches back to the previous script, `archive.sh`, for one release.

Videos and Live Photos get an H.264 MP4 preview (`videos/<path>.mp4`: up to 1280×720 for videos, 720×720 without sound for Live Photos) so they play in any browser.

## How photos reach the browser

- **Signed in:** `/api/me` (called when the app loads) sets three CloudFront signed cookies with `Path=/media/`, `HttpOnly` and `Secure`. Their policy allows `https://<app>/media/households/<your household>/*` for 6 hours (the app renews them). Cards carry stable addresses, `/media/households/<hh>/<account>/(thumbs|previews|videos)/<path>`.
- **CloudFront** checks the cookies against the key group (`media.tf`). A viewer-request function maps `/media/<key>` to the archive bucket and refuses anything but previews, thumbnails and videos. CloudFront reads the bucket through origin access control, and the bucket policy only allows those three folders. Responses are cached at the edge and in the browser for a day (`Cache-Control: private, max-age=86400`).
- **Keys:** `./keepsake deploy` makes the RSA key pair once. The private half goes straight into SSM (`/<project>/media-signing-key`), never into Terraform state; the public half is `infra/media-public-key.pem`.
- **Everything else:** originals (downloads after a restore) and shared albums (visitors have no cookies) use 1-hour signed S3 links. If a tab outlives the cookies, the app renews them through `/api/me` and retries the photo once.
- **The viewer** shows the grid's thumbnail at once and fades the full preview in over it, so moving between photos never flashes. It also fetches the next photos' previews ahead of time.

## How search works

**Indexing.** The indexer stores the scene vector in `photos`, with metadata `household`, `member` (the account), `year` and `type`. Each face vector is compared against `faces`, filtered to the same household. If cosine similarity is at least `FACE_MATCH_THRESHOLD` (0.5), the face joins that person; otherwise it starts a new, unnamed person.

**Searching** (`api/app/query.py`). A query such as *"me and my son in the park 2019"* is split into:

- **People:** names and nicknames; "me" is whoever this user marked as themselves.
- **Year:** `2019`.
- **Videos:** the word "videos".
- **Scene text:** everything left over, here *"in the park"*.

The scene text becomes a vector with the same model (`store/embeddings.py`). The text model runs in its own small Lambda,
`keepsake-search`. A schedule pings it every 5 minutes so it stays loaded, and it's quantized to int8 when the image is
built: 140 MB instead of 550, and it ranks photos almost exactly like the full model (cosine 0.98–0.99 between the two).
Before this, the model loaded inside the web API on the first search after a quiet spell, which took 45–120 s. API Gateway
gives up after 30 s, so those searches came back empty. Each search's vector is also cached in DynamoDB for 180 days,
under a hash of the household and the words, so a repeated search needs no model at all.

Then:

- **People named:** the results are the photos where *all* of them appear, ranked by how well they match the scene text.
- **No people:** an S3 Vectors query, always filtered to the household, returns the top 100.
- **Only real matches:** photos must be at least `MATCH_FLOOR` (0.12 cosine) alike to the words. This was measured on a real
  library: "at beach" among 1,038 photos of two people gives 50; made-up words give none. When nothing reaches it, the 12
  closest are shown with a note saying there were no clear matches.

## API code layout

```
api/app/
  api.py          Lambda entry: schedules ({"job": ...}) -> background.py, web requests -> web/app.py
  web/            the HTTP layer
    http.py         Request (with the signed-in User), Response, HttpError
    router.py       Router + Access (PUBLIC / MEMBER / ADMIN), path placeholders like {item} and {album}
    middleware.py   the pipeline every request goes through, in order
    app.py          runs the pipeline and turns results into Lambda responses (+ security headers)
  routes/         the endpoints, one module per area (session, photos, items, library, collections, albums,
                  shares, people, accounts, members, storage); each only parses input, calls services, shapes output
  services/       the rules: links, cards, places (library/hidden/deleted), guards (ownership), collections,
                  originals, library (hide/delete), accounts, tasks (queues), maintenance (background jobs)
  background.py   jobs by name (JOBS); worker.py runs queued ones, purge.py erases
  indexer.py, store.py, auth.py, media.py, query.py, jobs.py   as before
```

**Every request goes through the middleware**, in this order: `error_boundary` (any failure becomes a JSON error;
500s are logged, never shown) → `resolve_route` (404/405) → `csrf_guard` (changes need the `X-Keepsake` header) →
`authenticate` (a valid session for a current member, unless the route is public) → `authorize` (admin routes).

**Every route declares its access**, and the router refuses one that doesn't. Only signing in, signing out and
shared-album links are public. Tests walk every registered route and check that, without a session or with a
made-up one, each non-public route answers 401, admin routes answer 403 to members, and every change needs the
CSRF header, so a new endpoint can't be left open by accident.

**Adding an endpoint:** pick the module in `routes/` (or add one and import it in `routes/__init__.py`), then

```python
@router.post("/api/albums/{album}/pin", access=Access.MEMBER)
def album_pin(req: Request, album_id: str):
    album = guards.album(req, album_id)      # 404 unless it's this household's
    ...
```

Slow or bulk work goes to the queue: `tasks.enqueue("job_name", req.household, **payload)` and a function in
`background.JOBS`. Jobs for one household run in the order they were queued.

## Media types (Videos, Selfies, Panoramas, ...)

Like Apple's Photos, every photo is sorted into media types automatically (**Albums → Media types**, the photo's
details, and searches such as "selfies 2023"). The indexer files an item into each type it belongs to
(`collections_of` in `api/app/indexer.py`), from three sources:

| Source | Types |
|---|---|
| Apple (pyicloud), on the asset record | Screenshots (`assetSubtypeV2`), Bursts (`burstId`) |
| Apple's smart albums, listed each run | Panoramas, Slo-mo, Time-lapse, Screenshots |
| The photo's own file (`make_previews.py`) | Selfies (front-camera lens in EXIF), Portraits (HEIC depth map), Screenshots (EXIF comment), Slo-mo (100+ fps) |
| What the item shows | Videos, Live Photos, RAW (`.dng` etc.), very wide photos (panoramas), PNGs with no camera (screenshots) |

New photos carry their types in their item file. For photos already in Keepsake, each archive run writes
`households/<hh>/<account>/meta/apple.tags.json` (Apple's types, by Keepsake item); uploading it notifies the indexer
like an item file does, and the indexer adds the types to those items. Apple's types only cover photos still in iCloud;
Selfies and Portraits need the original file, so photos archived before this feature only get them if they're processed again.

## Places and trips

Where a photo was taken comes from its GPS, looked up offline in `api/app/data/places.tsv.gz` (every place with
1,000+ people, from GeoNames): the nearest town within 40 km, and its country (`indexing/placenames.py`). The
indexer stores it on the item (`place`) and files the photo into two place collections, `in:<cc>` and
`in:<cc>:<town>`, exactly like media types, so hiding, deleting and re-dating move them too. Their names are kept
under `PLACENAMES#<household>`, which is what search matches place words against ("Pokhara 2023", "me in Japan").

Trips (`services/trips.py`) are worked out by the `trips` job (daily, and after backfill) from the map index: home is
the town with the most photos; a trip is a run of 6+ photos taken over 100 km from home, at most 3 days apart, ended
by a photo back home. Saved as `TRIPS#<household>` rows; a trip's page shows every library photo from its first to its
last day away, including ones without a location.

## DynamoDB layout (single table)

| pk | sk | What |
|---|---|---|
| `HH#<hh>` | `META` | household (name) |
| `HH#<hh>` | `MEMBER#<email>` | who can sign in, role (owner/admin/member), status |
| `USER#<email>` | `HH#<hh>` | which household an email belongs to |
| `HH#<hh>` | `ACCOUNT#<id>` | iCloud account: Apple ID, status, last_run, keep_days, delete_from_icloud; `gsi2` = `ACCOUNTS` / `<hh>#<id>` |
| `SESSION#h:<sha256>` | `META` | browser session (TTL); keyed by a hash of the cookie, never the cookie itself |
| `USERSESS#<email>` | `SESSION#h:<sha256>` | that person's sessions, for **Sign out everywhere** (TTL) |
| `AUTH#<state>` | `META` | in-flight sign-in (TTL) |
| `ITEM#<id>` | `META` | a photo/video; `gsi1` = `<place>#<hh>#<account>` / `<taken_at>#<id>`, where place is `TL` (the timeline), `HIDDEN`, `TRASH` (Recently Deleted, with `trashed_at`) or `ERASED` (a small marker left by `purge.py` so the photo is never re-added) |
| `PERSON#<pid>` | `META` | a person (face group); `gsi2` = `PEOPLE#<hh>` / `<pid>` |
| `PERSON#<pid>` | `ITEM#<taken_at>#<id>` | photos of this person |
| `PERSON#<pid>` | `FACE#<face_id>` | faces in this group (used when merging) |
| `FACE#<face_id>` | `META` | one face: person, item, box |
| `HH#<hh>` | `RUN#<account>#<started>` | one finished archive run (state, files, message) for **History** |
| `HH#<hh>` | `ALBUM#<id>` | an album: name, count, cover |
| `ALBUM#<id>` | `ITEM#<item>` | a photo in that album |
| `FAV#<hh>#<email>` | `ITEM#<item>` | one person's favourite |
| `ASSET#<hh>#<account>` | `<Apple asset ID>` | the archive ledger: files (key, size, SHA-256), archived/adopted, previews version, recent, deleted from iCloud, gone |
| `MONTHS#<hh>` | `<account>#<YYYY-MM>` | photos in that month (`count`), for the timeline's year rail; added to by the indexer, recounted by `backfill` |
| `COLL#<hh>#<type>` | `<taken_at>#<id>` | a photo in a media type (`videos`, `selfies`, `live`, `portrait`, `panoramas`, `timelapse`, `slomo`, `bursts`, `screenshots`, `raw`), with its account |
| `COLLS#<hh>` | `<account>#<type>` | photos of that media type (`count`); kept by the indexer, recounted by `backfill` |
| `SHARE#<token>` | `META` | an album share link: household, album, expires (TTL); looked up without sign-in |
| `HH#<hh>` | `SHARE#<album>#<token>` | the same link, for listing and turning off; `views` counts opens |
| `QVEC#<sha256>` | `META` | a cached search vector (float32 bytes), keyed by a hash of household + words (TTL 180 days) |
| `RESTORES#<hh>` | `<YYYY-MM-DD>` | bytes of originals asked back today, for the daily limit (TTL) |
| `BILL` | `<YYYY-MM>` | last month's AWS bill by service, fetched once a month from Cost Explorer (not in hosted mode) |
| `FACESUGG#<hid>` | `LIST` | "Same person?" suggestions: face groups whose average faces are 0.45+ alike, worked out by the `same_person` job (at most daily, when the People page asks) |
| `NOTSAME#<hid>` | `<pid>#<pid>` | two people someone said are different, never suggested again |
| `DUPS#<hid>` | `INFO` / `PAGE#<n>` | possible duplicates: groups of photos whose scene vectors are 0.97+ alike, from the `duplicates` job (at most daily, when the page asks; ~40 s for 20,000 photos) |
| `DUPOK#<hid>` | `<hash of the group's ids>` | a group someone said isn't duplicates |
| `FACESUGG#<hid>` / `DUPS#<hid>` | `QUEUED` | when the job was last started, so it's queued at most once an hour |

Account rows also carry `storage` (originals, previews and video sizes, counted daily by the `daily` job) and `delete_enabled_at`, used for **Storage & savings**.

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
