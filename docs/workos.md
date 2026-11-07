# Setting up WorkOS sign-in

Keepsake uses [WorkOS AuthKit](https://workos.com/docs/user-management) for sign-in. It provides the sign-in and sign-up pages, password resets, Google/Apple sign-in and passkeys. Keepsake itself decides *who* may use your Keepsake: the owners in `.env`, plus the people you invite from the app.

## 1. Create the account and keys (before `make deploy`)

1. Sign up at **dashboard.workos.com**. Use the **Production** environment for your real Keepsake; *Staging* is fine for trying things out.
2. Open **API Keys** and copy:
   - the **Client ID** (`client_…`) into `KEEPSAKE_WORKOS_CLIENT_ID` in `.env`;
   - the **Secret key** (`sk_…`) into `KEEPSAKE_WORKOS_API_KEY` in `.env`.

   `make deploy` stores the secret key encrypted in your AWS account (SSM Parameter Store). It never goes into Terraform state or the web app.
3. Open **Authentication** and turn on the methods you want:
   - **Email + Password** (recommended);
   - **Google OAuth**, **Sign in with Apple** and **Passkeys** (optional; the dashboard explains each).

## 2. Point WorkOS at your Keepsake (after `make deploy`)

`make workos` prints your exact values. In the dashboard, open **Redirects**:

| Setting | Value |
|---|---|
| Redirect URIs (set as **default**) | `https://<your-keepsake>.cloudfront.net/api/auth/callback` |
| Sign-out redirect | `https://<your-keepsake>.cloudfront.net/signin` |
| App homepage URL | `https://<your-keepsake>.cloudfront.net/` |

## 3. Sign in

Open your Keepsake address and click **Sign in**. The first time, choose **Sign up** on the WorkOS page with an email from `KEEPSAKE_ADMINS`; that makes you an owner. Setup then continues in the app.

## Inviting family

In **Settings → Family access**, invite people by email. WorkOS sends them an invitation email to create their sign-in. Keepsake only lets in people who were invited (or owners). If someone signs up without an invitation, they see "you don't have access yet".

## Notes

- **Branding:** you can change the sign-in page's logo and colours in the WorkOS dashboard (**Branding**). The Keepsake icon is in `web/public/icon.svg`.
- **Custom domain:** if you later put Keepsake on your own domain (e.g. photos.example.com), update the three redirect URLs. The app derives its address from the CloudFront distribution in `infra/api.tf` (`PUBLIC_URL`).
- **Rotating the secret key:** create a new key in the dashboard, update `.env`, run `make deploy`, then delete the old key. The API picks up the new key on its next cold start, within about 15 minutes.
