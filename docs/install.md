# Run your own Keepsake

This guide sets up your own copy of Keepsake, in **your own AWS account**, for your family. Nobody else (including
whoever wrote Keepsake) ever sees your Apple passwords, photos or faces: everything runs in your account and stays
there.

It takes about an hour, most of it waiting. You don't need to know AWS or Terraform; you do need to be comfortable
copying commands into a terminal.

**Contents:** [What you'll end up with](#what-youll-end-up-with) ·
[Before you start](#before-you-start) ·
[1. Get the code](#1-get-the-code) ·
[2. Create an AWS account](#2-create-an-aws-account) ·
[3. Set up sign-in (WorkOS)](#3-set-up-sign-in-workos) ·
[4. Configure](#4-configure) ·
[5. Deploy](#5-deploy) ·
[6. Finish in the app](#6-finish-in-the-app) ·
[Keeping it up to date](#keeping-it-up-to-date) ·
[Troubleshooting](#troubleshooting) ·
[Removing it](#removing-it)

---

## What you'll end up with

- A private website (on an AWS address like `https://d1234abcd.cloudfront.net`) that your family signs in to, on a
  phone or a computer. It installs to the home screen like an app.
- Every iCloud account you connect is archived once a month: photos older than a year (you choose) are copied to
  **S3 Glacier Deep Archive**, checked, and, only if you turn it on, removed from iCloud to free up space.
- Search by people, places and what's in the photo, Years/Months/Days like Apple Photos, albums, trips, a map and
  "On this day", all from previews kept in your account.

**What it costs:** a few dollars a year for most families. For 50,000 photos (~200 GB), about US$1 a month for
storage, plus US$1–2 once for the first big archive run. Sign-in (WorkOS) is free for up to a million users. The
details are in the [README](../README.md#what-it-costs). A budget alert emails you if AWS spending goes over US$10 a
month (you can change that).

## Before you start

You need:

| | |
|---|---|
| **A computer** | A Mac or Linux. On Windows, use **WSL 2** (Ubuntu) and run everything inside it. |
| **Docker Desktop** | [docker.com/products/docker-desktop](https://www.docker.com/products/docker-desktop/). Start it and leave it running. Keepsake runs the AWS CLI, Terraform and Node inside Docker, so you don't install them. |
| **Git** | Already on most Macs (`git --version`; if it isn't, macOS offers to install it). |
| **An AWS account** with a payment card | Step 2 walks you through it. |
| **A WorkOS account** (free) | For the sign-in page. Step 3. |
| **Each family member's Apple ID and password** | And their iPhone nearby, for the 6-digit code Apple sends when you connect them. |

**Good to know before connecting iCloud:**

- If an Apple ID has **Advanced Data Protection** on, turn on **Settings → [name] → iCloud → Access iCloud Data on
  the Web** on that iPhone first. Without it Apple doesn't let anything outside your devices read the photos.
- Keepsake reaches iCloud the same way icloud.com does, through the open-source **pyicloud** library. Apple doesn't
  offer an official photos API, so a change on Apple's side can occasionally break archiving until pyicloud is
  updated. When that happens runs stop safely, you get an email, and nothing is deleted.

## 1. Get the code

Open a terminal and run:

```bash
git clone https://github.com/ojha007/keepsake.git
cd keepsake
```

Want to keep your own changes? **Fork** the repository on GitHub first and clone your fork instead.

Every command below is run from this `keepsake` folder. `make help` lists them all.

## 2. Create an AWS account

1. Sign up at [aws.amazon.com](https://aws.amazon.com/) (choose the **Basic, free** support plan).
2. **Protect it:** sign in as the root user, open **Security credentials**, and add **MFA** (an authenticator app or
   a passkey). The account will hold your family's photos.
3. **Create a user for deploying** (you shouldn't use the root user day to day):
   1. Open **IAM → Users → Create user**. Name it `keepsake-deploy`. Don't give it console access.
   2. **Attach policies directly → AdministratorAccess.** Keepsake creates storage, a database, functions,
      a website and alarms, so the first deploy needs wide permissions.
   3. Open the new user → **Security credentials → Create access key → Command Line Interface (CLI)**. Copy the
      **Access key ID** and **Secret access key** (you only see the secret once).
4. **Pick a region** close to you, where Amazon **S3 Vectors** (used for search) is available. The default is Sydney
   (`ap-southeast-2`). AWS's [services by region](https://aws.amazon.com/about-aws/global-infrastructure/regional-product-services/)
   page shows where S3 Vectors runs. Choose now: moving later means starting again.

Now sign in from the terminal. The key is saved in `~/.aws` on your computer (like the regular AWS CLI does), never
in the project folder:

```bash
make init        # creates .env and infra/terraform.tfvars, and checks Docker
make configure   # paste the access key ID and secret; region: the one you picked; output format: json
```

## 3. Set up sign-in (WorkOS)

Keepsake doesn't store passwords for your family's Keepsake sign-in; **WorkOS AuthKit** does (email and password,
Google, Apple, passkeys). Follow **part 1** of [docs/workos.md](workos.md) now: create the account and copy the
**Client ID** (`client_…`) and **API key** (`sk_…`). You'll do part 2 after deploying.

## 4. Configure

Two files, both created by `make init`:

**`.env`: personal details and keys.** Private: it's git-ignored and never leaves your computer except as encrypted
settings in your own AWS account.

```bash
KEEPSAKE_ALERT_EMAIL=you@example.com     # who gets alert emails (a run failed, Apple wants a new sign-in, ...)
KEEPSAKE_ADMINS=you@example.com          # owners: full access the first time they sign in (comma-separate several)
KEEPSAKE_WORKOS_CLIENT_ID=client_...     # from step 3
KEEPSAKE_WORKOS_API_KEY=sk_...           # from step 3
```

**`infra/terraform.tfvars`: everything else.** The defaults are sensible; the ones you're most likely to change:

| Setting | Default | What it does |
|---|---|---|
| `region` | `"ap-southeast-2"` | The AWS region from step 2. Uncomment the line if you picked another. |
| `schedule_timezone` | `"Australia/Melbourne"` | Your time zone ([list](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones)), for the monthly run. |
| `schedule_expression` | 3:17am on the 2nd of each month | When the monthly archive runs. |
| `keep_days` | `365` | Photos newer than this stay in iCloud. Each account can change it in the app. |
| `monthly_budget_usd` | `10` | Email when the whole AWS account's monthly bill approaches this. |
| `faces_enabled` | `true` | Group photos by face. `false` for scene search only. |
| `project` | `"keepsake"` | Name prefix for everything in AWS. Change it only before the first deploy (useful for two copies in one account). |

Leave `open_signup = false`. That's for hosting Keepsake for other families ([docs/hosting.md](hosting.md)), which
you shouldn't do without reading that page.

## 5. Deploy

```bash
make deploy
```

The first deploy takes about 15–20 minutes. It builds the website and two container images, uploads them, then
shows a **plan** of everything it will create in AWS. Read it if you like, then type **yes**.

When it finishes it prints your web address and **two URLs for WorkOS**. Now:

1. **Finish WorkOS:** follow **part 2** of [docs/workos.md](workos.md), pasting those URLs in. (`make workos` shows
   them again.)
2. **Confirm the alert email:** AWS sends a "Subscription Confirmation" email to `KEEPSAKE_ALERT_EMAIL`. Click the
   link, or alerts won't reach you.
3. *(Optional)* Keepsake itself never uses the deploy key; only the commands you run (`make deploy`, `make logs`,
   `./keepsake backfill`, ...) do. If you rarely run them, **deactivate the key** in IAM and turn it back on when
   you need it.

## 6. Finish in the app

Open the web address (`make open` prints it) and sign in with your owner email. The app walks you through:

1. **Name your family** (only you see it).
2. **Connect iCloud:** enter an Apple ID and its password, then the 6-digit code that appears on that person's
   iPhone. The password is stored encrypted in your AWS account (SSM Parameter Store) and never shown again.
3. **Invite your family:** they get an email to create their own sign-in. Make someone an admin if they should be able
   to connect iCloud accounts or delete photos.

Then start the first archive (**Settings → iCloud accounts → Archive now**). A big library takes a few hours;
previews appear as it goes, and **Watch live** shows what it's doing. Connect the other family members the same way.

**Freeing up iCloud space** is off until you turn it on. Look through the app first: open a few old photos and a
video, try **Get original** on one, and check **Settings → Storage & savings**. When you're happy, turn on **Free up
iCloud space** for each account. From the next run, archived photos older than `keep_days` are moved to iCloud's
**Recently Deleted** (Apple keeps them there for 30 days), and only once their archived copy is checked again.
Then you can move to a smaller iCloud+ plan.

Apple asks for a new sign-in about every two months. You get an email and a banner in the app; tap **Reconnect** and
type the code.

## Keeping it up to date

```bash
git pull
make deploy
./keepsake backfill   # only when the release notes say so; harmless otherwise
```

Your `.env` and `infra/terraform.tfvars` are git-ignored, so `git pull` never touches them. Terraform's record of what
it created is kept in an S3 bucket in your account (not on your computer), so you can deploy from another computer
too: clone, copy over `.env` and `infra/terraform.tfvars`, `make configure`, `make deploy`.

## Troubleshooting

| What you see | What to do |
|---|---|
| `Docker isn't running` | Start Docker Desktop and wait until it says it's running. |
| `Not signed in to AWS` / `InvalidClientTokenId` | Run `make configure` again with a working access key. |
| `Error acquiring the state lock` | Another deploy is still running (or one was interrupted). Wait for it; if none is running, `./keepsake tf force-unlock -force <lock ID from the message>`. |
| The sign-in page says the redirect URI is invalid | Part 2 of [docs/workos.md](workos.md) wasn't done, or was done in the other WorkOS environment (Staging vs Production). |
| Connecting iCloud says setup isn't complete | Turn on **Access iCloud Data on the Web** (see [Before you start](#before-you-start)), sign in at icloud.com once, then try again. |
| "Apple has updated iCloud's terms" | Sign in at icloud.com (or open Settings on the iPhone), accept, then **Reconnect**. |
| A run failed | The email says why. `make logs A=<account>` shows the details; [docs/operations.md](operations.md#alert-emails) explains each alert. |
| Photos are in the wrong month or missing from the map | `./keepsake backfill`. |

More: the runbook [docs/operations.md](operations.md) (alerts, restores, backups, costs), the design
[docs/architecture.md](architecture.md) and the security model [docs/security.md](security.md).

## Removing it

The archive is protected against accidental deletion, so removing Keepsake takes a few deliberate steps (download
anything you want to keep first; restores take hours). They're in
[docs/operations.md → Uninstalling](operations.md#uninstalling).

## Licences

Before relying on Keepsake, check the licences of what's inside (in the [README](../README.md#licences-of-whats-inside)).
In particular the face-grouping models (InsightFace buffalo_l) are for **non-commercial use only**: fine for your
family, not for charging other people. Place names come from GeoNames (CC BY 4.0).
