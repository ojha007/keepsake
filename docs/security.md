# Security

What protects your photos, and what's still up to you. Reviewed December 2026.

## Who can see what

| Who | Can see | How it's enforced |
|---|---|---|
| Family members you invited | The household's photos, albums, people, map | WorkOS sign-in, then a session cookie (`__Host-keepsake`: HttpOnly, Secure, SameSite=Lax, 30 days). The database only keeps a hash of it. Every API call loads the membership again, and removing someone ends their sessions at once. **Settings → Sign out everywhere** ends all of your own. |
| Admins | Also iCloud accounts, activity logs, storage, members | Checked per route on the server |
| Anyone with a share link | That one album's photos and dates, until the link expires or is turned off | 192-bit random links; no names, places, cameras or other photos; `noindex` |
| Other households (if you ever share one installation) | Nothing of yours | Every query is limited to the signed-in household; the indexer refuses files filed under the wrong household |

## Photos

- **Originals** are in Glacier Deep Archive. They're only reachable through 1-hour signed links after a restore you ask for.
- **Previews, thumbnails and videos** load from `/media/` through CloudFront, unlocked by **signed cookies that only cover your household**. The cookies last 6 hours, are renewed by the app, are only sent to `/media/`, and are cleared on sign-out. Someone removed from the family loses access to photos within hours.
- **What CloudFront can reach:** a function refuses anything but previews, thumbnails and videos, and the bucket policy only lets this one CloudFront distribution read those three folders. It can't reach originals or the photo metadata files.
- **Protecting the archive:** the archive bucket is private, versioned, refuses plain HTTP and can't be removed by `terraform destroy`. The archiver may add to it but is explicitly denied deleting from it.
- **Deleting photos:** only admins can delete, and a deleted photo waits 30 days in Recently Deleted. Erasing is done by its own Lambda and role (`keepsake-purge`), the only one allowed to delete from the archive; the web API can't delete anything itself, and the purge Lambda only erases photos that are in Recently Deleted, inside their own account folder. Hiding (anyone) never deletes anything.

## Secrets

| Secret | Where it lives |
|---|---|
| iCloud passwords | SSM Parameter Store, encrypted. Write-only from the app; only the archiver reads them. |
| WorkOS API key | SSM, encrypted. Put there by `./keepsake deploy` from `.env`; never in Terraform state. |
| CloudFront signing key | SSM, encrypted. Made by `./keepsake deploy`; never in Terraform state or this folder. |
| Saved iCloud sessions | The private state bucket |
| Your settings | `.env` and `infra/terraform.tfvars`, both git-ignored |

## The web app

- **Headers:** a strict Content Security Policy (scripts only from the app itself, no inline scripts), HSTS, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`, and a `Permissions-Policy` refusing camera, microphone, location and payments.
- **Every API route goes through the same middleware:** sign-in check (a valid session for a current family member), admin check, and CSRF check, in one place (`api/app/web/middleware.py`). Each route must declare who may call it; only signing in/out and shared-album links are public, and tests check every registered route is refused without a session.
- **Cross-site requests:** every change needs a custom request header, which another site can't send.
- **Sign-in:** after signing in you're only sent back to a path on this site. Links such as `//evil.com` or `/\evil.com` are refused.
- **Abuse:** API Gateway limits the API to 20 requests a second (bursts of 50), and an AWS budget alert watches spending. Getting originals back from deep storage (which costs money) is limited to 50 GB per family per day (`RESTORE_GB_PER_DAY`).
- **No raw HTML:** the web app never renders HTML from data, so album names and log lines can't inject scripts.
- **Downloads:** names in download headers are cleaned of quotes and line breaks.

## Fixed in the December 2026 review

1. **Session cookies are stored hashed.** The table held each session's cookie value as its key, so a copy of the table (a backup or an export) could be used to sign in as anyone. It now holds a SHA-256 of it. Sessions from before the update aren't accepted, so everyone signs in once more after deploying, and any copy of the old values is useless.
2. **Sign out everywhere** (Settings → Your account), for a lost phone or a shared computer. Removing a family member now ends their sessions straight away, not just on their next request.
3. **Daily limit on getting originals back** (50 GB per family): a stolen session, or a stuck script, can't run up a bill restoring the whole archive.
4. **OS security updates in both images.** ECR's scan on push found 1 critical and 23 high findings in the archiver image's Debian packages (glibc, krb5, libxml2, libtiff) and 4 high in the API image (`rpm`). Both images now install the OS's security fixes when they're built. Rebuild (`make deploy`) every month or two to pick up new ones.
5. **The search model has its own Lambda with no data access:** its role can only write its own logs. Search vectors are cached by a hash, never the words, and separately for each household.

## Fixed in the November 2026 review

1. **Open redirect after sign-in:** `/\evil.com` slipped past the check. Now refused, with a test.
2. **`make dev-live` exposed on the local network:** it listened on every interface while carrying your session. It now listens on `127.0.0.1` only.
3. **Photo cookies:** shortened from 24 to 6 hours and renewed automatically.
4. **Download header injection:** file names are cleaned.
5. **`Permissions-Policy`** added.
6. **fflate** 0.8.2 → 0.8.3. The advisory was in unzipping, which Keepsake never does, but it's updated anyway. `npm audit --omit=dev` reports 0. The remaining advisories are in test-only tools that never ship.

## Up to you

- [ ] **MFA on your AWS root user and IAM user.** This is the most important one: whoever controls the AWS account controls the archive.
- [ ] **Switch WorkOS to Production** before inviting family (`docs/operations.md`).
- [ ] **Keep `.env` private.** If it ever leaks, rotate the WorkOS API key and `make deploy`.
- [ ] **Treat a `make dev-live` session value like a password.** Sign out on the deployed site to end it.
- [ ] *Optional:* a copy of the archive in a second AWS account, or S3 Object Lock, so even a compromised account can't destroy it.
