variable "region" {
  description = "AWS region. Sydney is closest to Melbourne."
  type        = string
  default     = "ap-southeast-2"
}

variable "project" {
  description = "Name prefix for all AWS resources. Change it only before the first deploy."
  type        = string
  default     = "keepsake"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,20}$", var.project))
    error_message = "project must be 3-21 lowercase letters, digits or dashes."
  }
}

variable "alert_email" {
  description = "Email address that gets an alert when a run fails (e.g. the iCloud login needs renewing)."
  type        = string

  validation {
    condition     = !strcontains(var.alert_email, "example.com")
    error_message = "Set alert_email in terraform.tfvars to your real email address."
  }
}

variable "keep_days" {
  description = "Default for new iCloud accounts: photos newer than this many days stay in iCloud (changeable per account in the app)."
  type        = number
  default     = 365

  validation {
    condition     = var.keep_days >= 30
    error_message = "keep_days must be at least 30."
  }
}

variable "storage_class" {
  description = "S3 storage class for archived media."
  type        = string
  default     = "DEEP_ARCHIVE"

  validation {
    condition     = contains(["DEEP_ARCHIVE", "GLACIER_IR", "GLACIER", "STANDARD_IA", "STANDARD"], var.storage_class)
    error_message = "Use DEEP_ARCHIVE, GLACIER_IR, GLACIER, STANDARD_IA or STANDARD."
  }
}

variable "schedule_expression" {
  description = "When to run (EventBridge Scheduler syntax). Default: 3:17am on the 2nd of every month."
  type        = string
  default     = "cron(17 3 2 * ? *)"
}

variable "schedule_timezone" {
  type    = string
  default = "Australia/Melbourne"
}

variable "ephemeral_storage_gib" {
  description = "Scratch disk for each run (21-200 GiB). Must hold one run's worth of photos."
  type        = number
  default     = 60 # one batch (BATCH_GB, 5 GB) plus its previews, with plenty to spare; above 20 GiB is billed

  validation {
    condition     = var.ephemeral_storage_gib >= 21 && var.ephemeral_storage_gib <= 200
    error_message = "ephemeral_storage_gib must be between 21 and 200."
  }
}

variable "image_tag" {
  type    = string
  default = "latest"
}

# ---------- web app ----------
variable "admin_users" {
  description = "Owners: these emails get full access on first sign-in. Everyone else is invited from the app."
  type        = list(string)

  validation {
    condition     = length(var.admin_users) > 0 && alltrue([for e in var.admin_users : can(regex("^[^@ ]+@[^@ ]+\\.[^@ ]+$", e)) && !strcontains(e, "example.com")])
    error_message = "Set admin_users in terraform.tfvars to at least one real email address."
  }
}


variable "faces_enabled" {
  description = "Group photos by face (open-source InsightFace, runs in the archive job). Set false for scene search only."
  type        = bool
  default     = true
}

# ---------- sign-in (WorkOS AuthKit) ----------
variable "workos_client_id" {
  description = "WorkOS client ID (client_...), from the WorkOS dashboard > API keys. Set KEEPSAKE_WORKOS_CLIENT_ID in .env."
  type        = string

  validation {
    condition     = can(regex("^client_[A-Za-z0-9]+$", var.workos_client_id))
    error_message = "workos_client_id should look like client_01H... (WorkOS dashboard > API keys)."
  }
}

variable "open_signup" {
  description = "false: invite-only (self-hosted). true: anyone who signs up gets their own private household (hosted mode)."
  type        = bool
  default     = false
}

variable "monthly_budget_usd" {
  description = "Email alert when the whole AWS account's monthly cost approaches this (US$). Keepsake alone is usually ~US$1."
  type        = number
  default     = 10
}

variable "archiver_vcpus" {
  description = "CPUs for each archive run (2, 4, 8 or 16). Previews and photo analysis use one CPU each, so more CPUs finish a big library proportionally sooner; you pay per second, so a run costs about the same either way."
  type        = number
  default     = 8

  validation {
    condition     = contains([2, 4, 8, 16], var.archiver_vcpus)
    error_message = "archiver_vcpus must be 2, 4, 8 or 16."
  }
}

variable "archiver_spot" {
  description = "Run archive runs on Fargate Spot: spare AWS capacity at a large discount. AWS can take it back with two minutes' warning; the run saves its progress and starts again by itself."
  type        = bool
  default     = true
}

variable "archiver_engine" {
  description = "How the archiver talks to iCloud: pyicloud (asset-by-asset, with the archive ledger) or icloudpd (the previous script, kept as a fallback for one release)."
  type        = string
  default     = "pyicloud"
  validation {
    condition     = contains(["pyicloud", "icloudpd"], var.archiver_engine)
    error_message = "archiver_engine must be pyicloud or icloudpd."
  }
}
