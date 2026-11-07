# Hosting Keepsake for other families (roadmap)

Keepsake is self-hosted today: one family per AWS account. The code is already shaped so that one deployment *can* serve many families. This page covers what exists, what's still missing, and what you'd be taking on.

## What's already built for multi-family hosting

| | How |
|---|---|
| **Households** | Every photo, person, iCloud account and member belongs to a household (`HH#<id>` in DynamoDB, `households/<id>/…` in S3, a `household` filter on every vector search). |
| **Isolation in code** | Every API route resolves the signed-in user's household and only reads or writes inside it. The indexer refuses item files whose household doesn't match their S3 location. Tests cover cross-household access. |
| **Open sign-up** | `open_signup = true` in `infra/terraform.tfvars`: anyone who signs up with WorkOS gets a brand-new household as its owner. |
| **Roles** | owner, admin and member per household. |
| **Per-account jobs** | One task definition. The monthly dispatcher starts a run per linked account across all households. |

## What you'd still need before charging anyone

1. **Legal:**
   - A privacy policy and terms.
   - Explicit consent for face recognition: face data used to identify people is *sensitive information* under Australia's Privacy Act.
   - A data-breach response plan.
2. **iCloud passwords:** holding other people's Apple ID passwords and sessions is the biggest risk. For a real product, replace password-based iCloud access with a **phone app that uploads from the Photos library**, as Google Photos and Immich do. That needs no Apple password and works with Advanced Data Protection.
3. **Stronger isolation:**
   - A KMS key per household (or at least a customer-managed key).
   - S3 access scoped by household prefix through per-request IAM session policies.
   - Separate vector indexes per household above a certain size.
4. **Billing and limits:**
   - Stripe subscriptions.
   - Per-household storage and run quotas, and limits on the face index.
   - A Fargate concurrency cap for the monthly dispatch.
5. **Account lifecycle:**
   - Export everything.
   - Delete everything, including the archive, vectors, faces and the password.
   - Owner transfer.
6. **A face model you can use commercially:** InsightFace's buffalo_l weights are non-commercial only.
7. **Operations:** a custom domain, WAF rate limits, support tooling, uptime monitoring and backups of the state bucket.

## Recommended path

1. **Keep it self-hosted** for friends and family. Each family has its own AWS account and WorkOS project.
2. **Make self-hosting easier:** a one-click AWS template, and a Docker image with prebuilt models.
3. If there's real demand, **build the phone uploader first**, then turn on hosted mode with the items above.
