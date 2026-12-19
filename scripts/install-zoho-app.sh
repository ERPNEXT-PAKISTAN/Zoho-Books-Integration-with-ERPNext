#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

site_name="$(require_env SITE_NAME)"
image="$(require_env CUSTOM_IMAGE)"
base_tag="$(require_env CUSTOM_TAG)"
new_tag="zoho-$(date -u +%Y%m%dT%H%M%SZ)"

"$ROOT_DIR/scripts/backup.sh"

docker build \
  --build-arg "BASE_IMAGE=$image:$base_tag" \
  --tag "$image:$new_tag" \
  --file "$ROOT_DIR/images/zoho.Containerfile" \
  "$ROOT_DIR"

docker run --rm --pull=never --entrypoint bench "$image:$new_tag" version | tee /tmp/zoho-candidate-versions.txt
if ! grep -Eq '^zoho_invoice_sync[[:space:]]+0\.1\.' /tmp/zoho-candidate-versions.txt; then
  printf 'Candidate image does not contain zoho_invoice_sync.\n' >&2
  exit 1
fi
docker run --rm --pull=never --entrypoint /home/frappe/frappe-bench/env/bin/python "$image:$new_tag" -m pip check

python3 - "$ROOT_DIR/.env" "$new_tag" <<'PY'
from pathlib import Path
import sys
path = Path(sys.argv[1])
new_tag = sys.argv[2]
lines = path.read_text().splitlines()
for index, line in enumerate(lines):
    if line.startswith("CUSTOM_TAG="):
        lines[index] = f"CUSTOM_TAG={new_tag}"
        break
else:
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
compose exec -T backend bench --site "$site_name" list-apps
printf 'Installed zoho_invoice_sync in %s using %s:%s.\n' "$site_name" "$image" "$new_tag"
