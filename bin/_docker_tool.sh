#!/usr/bin/env bash
# Shared by bin/aws, bin/terraform and bin/npm: run official tool images instead of installing them.
#   - your AWS login lives in ~/.aws on your Mac (created on first `./keepsake aws configure`)
#   - AWS_PROFILE / AWS_REGION / access-key env vars are passed through if set
set -Eeuo pipefail

AWS_CLI_IMAGE="${AWS_CLI_IMAGE:-amazon/aws-cli:2.38.6}"
TERRAFORM_IMAGE="${TERRAFORM_IMAGE:-hashicorp/terraform:1.16.7}"
NODE_IMAGE="${NODE_IMAGE:-node:22.23.2-alpine}"
export ROOT
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

mkdir -p "$HOME/.aws"
tty_flags=(-i)
[[ -t 0 && -t 1 ]] && tty_flags=(-it)   # interactive only when used from a terminal (not inside $(...))

env_flags=()
# AWS sign-in settings, plus any Terraform variables (TF_VAR_*) that ./keepsake built from your .env
for v in AWS_PROFILE AWS_REGION AWS_DEFAULT_REGION AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN $(compgen -e | grep '^TF_VAR_' || true); do
  [[ -n "${!v:-}" ]] && env_flags+=(-e "$v")
done

run_tool() {   # run_tool <image> <host dir to mount as /work> <args...>
  local image=$1 workdir=$2; shift 2
  # ${arr[@]+...} form: macOS ships bash 3.2, which treats an empty array as unbound under set -u
  docker run --rm "${tty_flags[@]}" ${env_flags[@]+"${env_flags[@]}"} \
    -v "$HOME/.aws:/root/.aws" \
    -v "$workdir:/work" -w /work \
    "$image" "$@"
}
