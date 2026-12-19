#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

env_value() {
  local key="$1"
  awk -F= -v wanted="$key" '$1 == wanted { sub(/^[^=]*=/, ""); print; exit }' "$ROOT_DIR/.env"
}

compose() {
  docker compose \
    --project-directory "$ROOT_DIR" \
    --env-file "$ROOT_DIR/.env" \
    --project-name erpnext-v17 \
    -f "$ROOT_DIR/compose.yaml" \
    -f "$ROOT_DIR/overrides/compose.mariadb.yaml" \
    -f "$ROOT_DIR/overrides/compose.redis.yaml" \
    -f "$ROOT_DIR/compose.v17.yaml" \
    "$@"
}

require_env() {
  local key="$1"
  local value
  value="$(env_value "$key")"
  if [[ -z "$value" ]]; then
    printf 'Missing %s in %s/.env\n' "$key" "$ROOT_DIR" >&2
    return 1
  fi
  printf '%s' "$value"
}

if [[ ! -f "$ROOT_DIR/.env" ]]; then
  printf 'Create the protected .env file before managing the stack.\n' >&2
  exit 1
fi
