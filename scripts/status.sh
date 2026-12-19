#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
compose ps -a
container_id="$(compose ps -q backend)"
if [[ -n "$container_id" ]] && [[ "$(docker inspect -f '{{.State.Running}}' "$container_id")" == true ]]; then
  compose exec -T backend bench version
fi
