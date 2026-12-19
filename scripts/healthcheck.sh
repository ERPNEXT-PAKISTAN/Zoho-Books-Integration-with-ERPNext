#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

site_name="$(require_env SITE_NAME)"
http_port="$(require_env HTTP_PUBLISH_PORT)"

compose ps -a
compose exec -T db healthcheck.sh --connect --innodb_initialized
compose exec -T redis-cache redis-cli ping
compose exec -T redis-queue redis-cli ping
compose exec -T backend bench --site "$site_name" list-apps
compose exec -T backend bench --site "$site_name" doctor
curl --fail --silent --show-error --head "http://127.0.0.1:${http_port}/"
