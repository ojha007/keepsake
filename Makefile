# Keepsake shortcuts. Every target calls ./keepsake or Docker, so nothing else needs installing.
#
#   make                      show this help
#   make deploy               build everything and deploy to AWS
#   make workos               URLs to paste into the WorkOS dashboard
#   make logs A=amir          follow archiver logs for one iCloud account (or: make logs-indexer / logs-api)
#
# iCloud accounts, family members and "archive now" live in the web app (Settings).
#
# Works with the GNU make that ships with macOS (3.81).

K := ./keepsake
A ?=

PY_IMAGE := python:3.12-slim

.DEFAULT_GOAL := help
.PHONY: help init configure deploy workos web push push-archiver push-api logs logs-indexer logs-api \
        status open retry backfill stop dev dev-live plan test test-api test-web lint fmt clean

help: ## Show this help
	@echo "Keepsake: make <target>"
	@echo
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  \033[1m%-15s\033[0m %s\n", $$1, $$2}'

# ---------- setup ----------
init: ## Create .env + infra/terraform.tfvars and check Docker + AWS sign-in
	@$(K) init

configure: ## Sign in to your AWS account (once)
	@$(K) aws configure

deploy: ## Build the web app + images and create/update everything in AWS
	@$(K) deploy

workos: ## Show the redirect URLs to set in the WorkOS dashboard
	@$(K) workos

web: ## Rebuild and upload only the web app
	@$(K) web

push: ## Rebuild and push both container images
	@$(K) push

push-archiver: ## Rebuild and push only the archiver image
	@$(K) push archiver

push-api: ## Rebuild and push only the API image (updates the Lambdas)
	@$(K) push api

plan: ## Show what a deploy would change, without changing anything
	@$(K) tf plan

# ---------- everyday ----------
logs: ## Follow archiver logs (A=<account> to filter, e.g. A=amir)
	@$(K) logs archiver $(A)

logs-indexer: ## Follow indexer logs
	@$(K) logs indexer

logs-api: ## Follow web API logs
	@$(K) logs api

status: ## Web address and indexing health
	@$(K) status

open: ## Print the web app address
	@$(K) open

retry: ## Retry photos that failed to index
	@$(K) retry-indexing

stop: ## Stop archive runs in progress (A=account for just one); everything finished is kept
	@$(K) stop $(A)

backfill: ## After an upgrade: bring already-indexed photos up to date (e.g. put them on the map)
	@$(K) backfill

# ---------- development ----------
NODE_IMAGE ?= node:22.23.2-alpine
# 127.0.0.1: only this computer can reach it (dev-live carries your session)
DEV_RUN = docker run --rm -it -p 127.0.0.1:5173:5173 -v "$(CURDIR)/web:/app" -w /app -e KEEPSAKE_POLL=1

dev: ## Run the web app on this computer with sample data (no AWS, no sign-in): http://localhost:5173
	@echo "Keepsake (sample data) at http://localhost:5173  (Ctrl+C to stop)"
	@$(DEV_RUN) -e KEEPSAKE_MOCK=1 $(NODE_IMAGE) sh -c '[ -d node_modules ] || npm ci --no-audit --no-fund; npm run dev -- --host 0.0.0.0'

dev-live: ## Run the web app on this computer against your deployed Keepsake: make dev-live SESSION=<cookie value>
	@[ -n "$(SESSION)" ] || { echo "Needs your session: see docs/development.md (make dev-live SESSION=...)"; exit 1; }
	@url="$$(./keepsake open | tail -n 1)"; echo "Keepsake (your real photos, via $$url) at http://localhost:5173  (Ctrl+C to stop)"; \
	  $(DEV_RUN) -e KEEPSAKE_API="$$url" -e KEEPSAKE_SESSION="$(SESSION)" $(NODE_IMAGE) \
	  sh -c '[ -d node_modules ] || npm ci --no-audit --no-fund; npm run dev -- --host 0.0.0.0'

test: test-api test-web ## Run all tests (in Docker)

test-api: ## Backend tests (Python, in Docker)
	@docker run --rm -v "$(CURDIR):/src" -w /src $(PY_IMAGE) sh -c \
	  'pip install -q --root-user-action=ignore "boto3==1.43.114" "moto[dynamodb,s3,ssm]" "pyicloud==2026.10.1" "cryptography==50.0.2" "pillow==12.3.0" "pillow-heif==1.8.1" "numpy==2.5.5" pytest && pytest -q api/tests archiver/tests && python -m py_compile archiver/*.py'

test-web: ## Web app tests (Vue, in Docker)
	@bin/npm ci --loglevel=error
	@bin/npm test

lint: ## Check shell scripts and Terraform formatting (in Docker)
	@docker run --rm -v "$(CURDIR):/mnt" -w /mnt koalaman/shellcheck:v0.10.0 -x keepsake bin/aws bin/terraform bin/npm bin/_docker_tool.sh archiver/archive.sh
	@$(K) tf fmt -check -recursive

fmt: ## Format Terraform files
	@$(K) tf fmt -recursive

clean: ## Remove local build output (web/dist, web/node_modules)
	rm -rf web/dist web/node_modules
