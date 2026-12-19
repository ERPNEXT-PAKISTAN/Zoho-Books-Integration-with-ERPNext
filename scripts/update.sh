#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

site_name="$(require_env SITE_NAME)"
image="$(require_env CUSTOM_IMAGE)"
frappe_branch="$(require_env FRAPPE_BRANCH)"
new_tag="${frappe_branch}-$(date -u +%Y%m%dT%H%M%SZ)"

"$ROOT_DIR/scripts/backup.sh"

docker buildx build \
  --load \
  --build-arg "FRAPPE_BRANCH=$frappe_branch" \
  --build-arg FRAPPE_PATH=https://github.com/frappe/frappe \
  --build-arg "CACHE_BUST=$new_tag" \
  --secret "id=apps_json,src=$ROOT_DIR/apps.json" \
  --tag "$image:$new_tag" \
  --file "$ROOT_DIR/images/layered/Containerfile" \
  "$ROOT_DIR"

candidate_versions="$(docker run --rm --pull=never --entrypoint bench "$image:$new_tag" version)"
printf '%s\n' "$candidate_versions"
for app in frappe erpnext hrms; do
  if ! printf '%s\n' "$candidate_versions" | grep -Eq "^${app}[[:space:]]+17\."; then
    printf 'Refusing update: candidate image does not contain Version 17 of %s.\n' "$app" >&2
    exit 1
  fi
done
for app in payments webshop builder shop offsite_backups raven zoho_invoice_sync; do
  if ! printf '%s\n' "$candidate_versions" | grep -Eq "^${app}[[:space:]]+"; then
    printf 'Refusing update: candidate image does not contain %s.\n' "$app" >&2
    exit 1
  fi
done
docker run --rm --pull=never --entrypoint /home/frappe/frappe-bench/env/bin/python "$image:$new_tag" -m pip check

python3 - "$ROOT_DIR/.env" "$new_tag" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
new_tag = sys.argv[2]
lines = path.read_text().splitlines()
found = False
for index, line in enumerate(lines):
    if line.startswith("CUSTOM_TAG="):
        lines[index] = f"CUSTOM_TAG={new_tag}"
        found = True
if not found:
    raise SystemExit("CUSTOM_TAG is missing from .env")
path.write_text("\n".join(lines) + "\n")
path.chmod(0o600)
PY

compose up -d
installed_apps="$(compose exec -T backend bench --site "$site_name" execute frappe.get_installed_apps)"
if [[ "$installed_apps" != *'"zoho_invoice_sync"'* ]]; then
  compose exec -T backend bench --site "$site_name" install-app zoho_invoice_sync
fi
compose exec -T backend bench --site "$site_name" migrate
printf 'Updated to %s:%s and migrated %s.\n' "$image" "$new_tag" "$site_name"
