# Keepsake

**The family photo archive.** Keepsake moves your older photos and videos out of iCloud into very cheap, durable storage in your own AWS account. It gives the family a private web app (it works great on phones) to find any of them again, with a search like *"me and my son at the beach"*.

- **Set up in the browser.** Sign in, name your family, connect each iCloud account (Apple ID + the 2FA code from your phone) and invite the family, all from the web app.
- **Frees up iCloud.** Each month, photos older than a year are archived and checked. Only if you turn on **Free up iCloud space** are they then removed from iCloud.
- **Costs a few dollars a year.** Originals go to S3 Glacier Deep Archive, about US$1 per TB per month.
- **Search like you talk.** Search by people ("Grandma", "my son", "me") and by what's in the photo ("park", "birthday cake", "snow"), plus filters like 2019, "videos" and "selfies".
- **Places and trips.** Every photo with a location gets its town and country (worked out offline, nothing leaves your account), so you can search "Pokhara" or "me in Japan 2023". Runs of photos away from home become **Trips** on the Albums page.
- **Sorted like Apple's Photos.** Media types are filled in automatically: Videos, Selfies, Live Photos, Portraits, Panoramas, Slo-mo, Time-lapse, Bursts, Screenshots and RAW.
- **Tidy up.** Hide photos you don't want to see (Albums → Hidden), or delete them: they wait 30 days in Recently Deleted, then are erased for good.
- **Private by design.** The photo AI runs on open-source models inside your own account. Sign-in uses WorkOS AuthKit, which supports email + password, Google, Apple and passkeys.
- **Ready to grow.** Every photo, person and setting belongs to a *household*. One switch (`open_signup`) lets a deployment host many families. See [docs/hosting.md](docs/hosting.md).

<p align="center"><i>See <a href="docs/screenshots.md">screenshots</a> of sign-in, setup, connecting iCloud, photos, people and settings.</i></p>

---

## How it works

```
 Browser ──► CloudFront ──► Vue web app
                └── /api ──► API Gateway ──► API (Lambda) ── session cookie ◄── WorkOS AuthKit (sign-in)
                                                │
                     Connect iCloud / Archive now / monthly schedule
                                                ▼
 iCloud ◄──pyicloud── Archiver (Fargate, one run per iCloud account)
                        link:    sign in to Apple; asks the web app for the 2FA code
                        archive: download old photos → S3 Deep Archive (verified) → previews +
                                 open-source analysis (jina-clip-v1 scenes, InsightFace faces) →
                                 optionally remove from iCloud (Recently Deleted, 30-day undo)
                                                │ items/<id>.item.json
                                                ▼
                        Indexer (Lambda) ──► S3 Vectors (scenes, faces) + DynamoDB (timeline, people)
```

More detail: [docs/architecture.md](docs/architecture.md).

## Quick start (about 30 minutes)

**New to this?** [docs/install.md](docs/install.md) is the full step-by-step guide to running your own Keepsake:
creating the AWS account, sign-in, configuring, deploying, connecting iCloud, updating and troubleshooting. The
short version:

You need:

- **An AWS account.**
- **A free WorkOS account**, for sign-in. The first million monthly users are free.
- **Docker Desktop.** Nothing else gets installed: the AWS CLI, Terraform and Node run in containers.

1. **WorkOS:** follow [docs/workos.md](docs/workos.md) to get a client ID and API key.
2. **Configure:**
   ```bash
   make init            # creates .env and infra/terraform.tfvars
   make configure       # AWS access key (admin), region ap-southeast-2
   ```
   Fill in `.env`. It's private and git-ignored:
   ```bash
   KEEPSAKE_ALERT_EMAIL=you@example.com
   KEEPSAKE_ADMINS=you@example.com            # owners: full access on first sign-in
   KEEPSAKE_WORKOS_CLIENT_ID=client_...
   KEEPSAKE_WORKOS_API_KEY=sk_live_...
   ```
3. **Deploy:**
   ```bash
   make deploy          # builds and creates everything (first time ~15 min); prints the WorkOS URLs
   ```
   Paste the printed URLs into the WorkOS dashboard (`make workos` shows them again). Then confirm the alert email AWS sends you.
4. **Open the web address** (`make open`) and sign in with your owner email. The app walks you through:
   - **Your family:** give the household a name.
   - **Connect iCloud:** enter the Apple ID and password, then type in the 6-digit code that appears on your iPhone.
   - **Invite family:** they get an email to create their sign-in.

   Start the first archive from there. A big library takes a few hours; previews appear as it goes.
5. **When you're happy,** open **Settings → iCloud accounts** and turn on **Free up iCloud space** for each account.

## Everyday use

Almost everything happens in the web app:

| Where | What |
|---|---|
| **Photos** | **Years · Months · Days · All Photos** like Apple Photos (Years and Months are photo cards: tap one to go a level deeper), **Whole / Squares / List** layouts, a **year rail** on the right to jump anywhere in your library (drag it, or tap a year), and your whole library by month (recent photos too, marked "still in iCloud"), **On this day** memories, search, play videos and Live Photos, **Get originals** back from deep storage |
| **People** | Name faces, add nicknames (`son, my son`), **This is me**, merge duplicates. **Same person?** asks about face groups that look alike (a child at different ages often ends up in several): one tap brings their photos together, so searches by name find them all |
| **Albums** | Your **Favourites** (each person has their own) and shared family albums. **Share** an album with a link that works without an account (for 1 day to 90 days; turn it off any time). **Possible duplicates** lists bursts and photos saved twice, with the best one picked to keep |
| **Select** (on any grid) | Tap **Select**, or long-press a photo on a phone, to favourite, add to an album, download as a zip, or get originals back for many photos at once |
| **Map** | Every photo with a location, clustered; the photos in view are listed under the map |
| **Settings → iCloud accounts** | Connect / **Reconnect** (when Apple asks again, about every 2 months), **Archive now**, how long to keep in iCloud, **Free up iCloud space**, **Show recent photos**, pause, **Watch live** (what the archiver is doing right now, with a progress bar), run **History** |
| **Settings → Storage & savings** | How much iCloud space has been freed, what's in the archive, and the estimated monthly storage cost |
| **Settings → Install the app** | Put Keepsake on your phone's home screen or computer's dock; it opens full-screen like an app |
| **Settings → Family access** | Invite people, make them admins, remove them |

From the computer that runs Keepsake:

| Command | What it does |
|---|---|
| `make deploy` | Apply code or settings changes |
| `make status` | Web address, indexing health |
| `./keepsake backfill` | After upgrading: put already-indexed photos on the map and into media types |
| `make logs A=amir` / `make logs-indexer` / `make logs-api` | Follow logs |
| `make test` | Run all tests (in Docker) |
| `make help` | Everything else |

The runbook (alerts, restores, upgrades, backups, uninstalling) is in [docs/operations.md](docs/operations.md). To work on the app on your computer (`make dev` runs it with sample data, `make dev-live` with your real photos), see [docs/development.md](docs/development.md). The security model and the latest review are in [docs/security.md](docs/security.md).

## What it costs

Approximate costs for a family with 50,000 photos (~200 GB) in Sydney:

| | One-off | Monthly |
|---|---|---|
| Originals in Deep Archive | ~US$3 upload requests | ~US$0.40 |
| Previews (S3 Standard, ~20 GB) | | ~US$0.50 |
| Video previews (720p, ~5 MB a minute of video) | | ~US$0.12 per 1,000 minutes of video |
| Archiver runs + photo analysis (Fargate Spot) | ~US$1–2 for the first big run | cents |
| Web app, API, search, database | | cents, mostly free tier |
| WorkOS sign-in | | free up to 1 million users |
| Getting an original back | ~US$0.02/GB + ~US$0.11/GB download | |

Archive runs use **Fargate Spot**, spare AWS capacity at a large discount. If AWS takes it back mid-run, the run saves its progress and starts again by itself (after three interruptions in a row it finishes on regular capacity). Turn it off with `archiver_spot = false`. The biggest saving is usually elsewhere: once your old photos are archived and freed, **move to a smaller iCloud+ plan**.

A monthly **AWS budget** (default US$10, `monthly_budget_usd` in `infra/terraform.tfvars`) emails you at 85% of actual spend and when the forecast goes over. **Settings → Storage & savings** shows last month's actual AWS bill by service, fetched once a month.

**The first month costs the most.** Every photo is uploaded to Deep Archive (charged per file), analysed and indexed once. For example, a library of about 160 GB came to about US$13 in its first month: archive runs ~US$6, one-off uploads and indexing ~US$4, tax ~US$1. The month after, it was under US$1 for the first week. After that it's mostly storage plus one archive run a month, about US$1–2 a month for that library.

## Security and privacy

- **Sign-in:**
  - WorkOS AuthKit, server-side code flow; the secret key never reaches the browser.
  - The session is an HttpOnly, Secure, SameSite cookie on the app's own domain.
  - Every change needs a custom request header, which blocks cross-site requests.
  - Removed family members are signed out on their next request.
- **iCloud passwords:** encrypted in SSM Parameter Store in your account. Only the API (to save them) and the archiver (to sign in) can read them; they're never sent back to the browser.
- **Household isolation:** every query is limited to the signed-in person's household, and the indexer rejects any file whose household doesn't match its location.
- **The archive is protected:** the archiver may add to the archive but is explicitly denied deleting from it. Versioning is on, and the bucket refuses `terraform destroy`.
- **Safe deletion from iCloud:** nothing leaves iCloud until it's verified in S3 (size + MD5) and has a preview, and a separate check confirms every old item was actually downloaded.
- **Web hardening:** strict Content Security Policy, HSTS and `X-Frame-Options: DENY`.
- **Photos in the app** come through CloudFront at `/media/…` on the app's own domain, so browsers and CloudFront cache them. They're unlocked by CloudFront signed cookies that cover only your household's previews, thumbnails and videos, valid for 6 hours (renewed automatically) and only sent to `/media/`. CloudFront can't reach originals or metadata. Originals and shared-album links use 1-hour signed S3 links.

## Sharing Keepsake with friends

- **Today (recommended):** each family runs its own copy in its own AWS account, with their own WorkOS project, using the Quick start above. They pay AWS a few dollars a year and own their data; you never hold their Apple passwords or photos. Share this folder or its Git repository, without `.env`, `infra/terraform.tfvars` or `infra/terraform.tfstate*` (already git-ignored).
- **Later (hosted):** set `open_signup = true` and anyone who signs up gets their own private household on your deployment. Read [docs/hosting.md](docs/hosting.md) first. Running Keepsake for other people makes you responsible for their passwords, photos and children's face data.

## Project layout

```
keepsake / Makefile    command-line tool and shortcuts (make help)
archiver/              Fargate job: archive.py + archiving/ (the run), icloud/ (pyicloud), previewing/, 2FA hand-off
api/                   Lambda image: web API, WorkOS sign-in, iCloud account management, indexer (+ tests)
web/                   Vue 3 web app: setup wizard, photos, people, settings (+ tests)
infra/                 Terraform: everything in AWS
bin/                   AWS CLI, Terraform and npm, run via Docker
docs/                  architecture, operations, WorkOS setup, hosting, screenshots
.github/workflows/     CI: tests, builds, lint
```

## Licences of what's inside

- **Your code:** Keepsake is your code; choose a licence before you share it publicly.
- **pyicloud, icloudpd and rclone:** MIT.
- **jina-clip-v1:** Apache-2.0.
- **Place names:** from [GeoNames](https://www.geonames.org), CC BY 4.0 (`api/app/data/`, rebuilt with `api/tools/build_placenames.py`).
- **InsightFace buffalo_l face models:** **non-commercial use only**. You'd need a different face model to charge for Keepsake.
- **Unofficial access to iCloud:** pyicloud uses the same access as iCloud.com. Apple can change iCloud in ways that break it until it's updated. When that happens, runs fail safely and you get an alert; nothing is deleted.
