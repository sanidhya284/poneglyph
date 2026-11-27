#!/usr/bin/env bash
# Poneglyph's deploy script (ADR 0038). Installed root-owned (0755) at /opt/poneglyph/deploy.sh and run
# ONLY as the forced command of the `poneglyph` user's deploy key:
#   restrict,command="/opt/poneglyph/deploy.sh" ssh-ed25519 AAAA... poneglyph-deploy
# so whatever command the client asks for arrives in SSH_ORIGINAL_COMMAND, and it must be one git SHA.
#
# Every run first prints "deploy.sh sha256 <hex>", the hash of this installed file. The deploy job
# compares it with deploy/deploy.sh at the commit it deploys and stops on a mismatch (ADR 0039).
#
# Input:
#   SSH_ORIGINAL_COMMAND  one 40-character lowercase git SHA, nothing else; or the word "sha256",
#                         which prints the hash line and exits 0 (the job's drift check)
#   stdin                 a short-lived GitHub token (the Actions job's GITHUB_TOKEN) for one image pull
# Steps: pull ghcr.io/...:<sha> -> check out <sha> -> migrate -> recreate the api -> poll /health.
# If the api isn't healthy within HEALTH_TIMEOUT seconds, roll back to the previous image and commit,
# and exit non-zero so the workflow fails. On success, keep only the KEEP_TAGS newest image tags.
# Migrations are additive only (CLAUDE.md rule 7), so the previous api still works after a rollback.
# Written for bash 3.2+ (macOS runs the stub tests).
set -euo pipefail
umask 027

ROOT="${PONEGLYPH_ROOT:-/opt/poneglyph}"
REPO="$ROOT/repo"
STATE="$ROOT/state"
IMAGE_REPO="${PONEGLYPH_IMAGE_REPO:-ghcr.io/sanidhya284/poneglyph}"
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-60}"
HEALTH_INTERVAL="${HEALTH_INTERVAL:-2}"
KEEP_TAGS="${KEEP_TAGS:-3}"
FIRST_IMAGE="poneglyph:prod"   # the image loaded by hand in P23a, before any automated deploy

log() { printf '%s deploy: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" | tee -a "$STATE/deploy.log"; }

compose() {
  (cd "$REPO" && docker compose -f docker-compose.prod.yml -f docker-compose.server.yml \
    --env-file .env.prod "$@")
}

healthy() {  # 0 once the api answers /health with 200 within HEALTH_TIMEOUT seconds
  local waited=0
  while [ "$waited" -le "$HEALTH_TIMEOUT" ]; do
    if compose exec -T api python -c \
      "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)" \
      >/dev/null 2>&1; then
      return 0
    fi
    sleep "$HEALTH_INTERVAL"
    waited=$((waited + HEALTH_INTERVAL))
    if [ "$HEALTH_INTERVAL" -eq 0 ]; then waited=$((waited + 1)); fi
  done
  return 1
}

switch_to() {  # <git ref> <image>: check out the compose files for <ref>, run the api from <image>
  git -C "$REPO" checkout -q --detach "$1"
  PONEGLYPH_IMAGE="$2" compose up -d --no-deps api
}

sha256_of() {  # <file>: its sha256 in hex (sha256sum on the server; shasum on macOS for the tests)
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | cut -d ' ' -f 1
  else
    shasum -a 256 "$1" | cut -d ' ' -f 1
  fi
}

# --- 0. which deploy.sh is this? (the job's drift check reads this line) ------------------------
log "deploy.sh sha256 $(sha256_of "${BASH_SOURCE[0]}")"
if [ "${SSH_ORIGINAL_COMMAND:-}" = "sha256" ]; then exit 0; fi

# --- 1. the request ------------------------------------------------------------------------------
SHA="${SSH_ORIGINAL_COMMAND:-}"
case "$SHA" in
  *[!0-9a-f]*|"") log "refused: the command must be one 40-character git SHA"; exit 2 ;;
esac
if [ "${#SHA}" -ne 40 ]; then log "refused: the command must be one 40-character git SHA"; exit 2; fi
IMAGE="$IMAGE_REPO:$SHA"

PREV_REF="$(git -C "$REPO" rev-parse HEAD)"
PREV_IMAGE="$(cat "$STATE/current-image" 2>/dev/null || echo "$FIRST_IMAGE")"
log "deploying $SHA (previous: ${PREV_REF:0:7} on $PREV_IMAGE)"

# --- 2. pull, with a throwaway docker config so no credential stays on disk ----------------------
TOKEN=""
IFS= read -r TOKEN || true
if [ -z "$TOKEN" ]; then log "refused: no registry token on stdin"; exit 2; fi
LOGIN_DIR="$(mktemp -d)"
trap 'rm -rf "$LOGIN_DIR"' EXIT   # removed even if the pull fails
printf '%s' "$TOKEN" | DOCKER_CONFIG="$LOGIN_DIR" docker login ghcr.io -u poneglyph-deploy --password-stdin >/dev/null
TOKEN=""
DOCKER_CONFIG="$LOGIN_DIR" docker pull -q "$IMAGE" >/dev/null
DOCKER_CONFIG="$LOGIN_DIR" docker logout ghcr.io >/dev/null 2>&1 || true
rm -rf "$LOGIN_DIR"
log "pulled $IMAGE"

# --- 3. code at the same commit, migrations, the new api -----------------------------------------
git -C "$REPO" fetch -q origin
git -C "$REPO" checkout -q --detach "$SHA"
PONEGLYPH_IMAGE="$IMAGE" compose run --rm migrate >/dev/null
log "migrations at head"
switch_to "$SHA" "$IMAGE"

# --- 4. health, or roll back ---------------------------------------------------------------------
if healthy; then
  printf '%s\n' "$SHA" > "$STATE/current-sha"
  printf '%s\n' "$IMAGE" > "$STATE/current-image"
  log "DEPLOYED $SHA"
else
  log "api not healthy within ${HEALTH_TIMEOUT}s: ROLLING BACK to ${PREV_REF:0:7} on $PREV_IMAGE"
  switch_to "$PREV_REF" "$PREV_IMAGE"
  if healthy; then
    log "ROLLED BACK: ${PREV_REF:0:7} is serving again"
  else
    log "ROLLBACK ALSO UNHEALTHY: investigate by hand (runbook)"
  fi
  exit 1
fi

# --- 5. keep the KEEP_TAGS newest image tags (never the current or the previous one) -------------
kept=0
for tag in $(docker image ls "$IMAGE_REPO" --format '{{.Tag}}'); do  # newest first
  ref="$IMAGE_REPO:$tag"
  if [ "$ref" = "$IMAGE" ] || [ "$ref" = "$PREV_IMAGE" ] || [ "$kept" -lt "$KEEP_TAGS" ]; then
    kept=$((kept + 1))
    continue
  fi
  docker image rm -f "$ref" >/dev/null && log "pruned $ref"
done
exit 0
