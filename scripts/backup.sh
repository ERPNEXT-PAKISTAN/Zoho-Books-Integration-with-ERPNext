#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

site_name="$(require_env SITE_NAME)"
custom_image="$(require_env CUSTOM_IMAGE)"
custom_tag="$(require_env CUSTOM_TAG)"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
destination="$ROOT_DIR/backups/$timestamp"
backend_id="$(compose ps -q backend)"

if [[ -z "$backend_id" ]]; then
  printf 'Backend is not running; start the stack before backing up.\n' >&2
  exit 1
fi

mkdir -m 700 -p "$destination/site-backups" "$destination/configuration"
chmod 700 "$ROOT_DIR/backups" "$destination" "$destination/site-backups" "$destination/configuration"
backup_path="/home/frappe/frappe-bench/sites/$site_name/private/backups"
docker exec "$backend_id" find "$backup_path" -maxdepth 1 -type f -printf '%f\n' | sort > "$destination/before.list"
compose exec -T backend bench --site "$site_name" backup --with-files
docker exec "$backend_id" find "$backup_path" -maxdepth 1 -type f -printf '%f\n' | sort > "$destination/after.list"
comm -13 "$destination/before.list" "$destination/after.list" > "$destination/new-files.list"

while IFS= read -r file_name; do
  [[ -n "$file_name" ]] || continue
  docker cp "$backend_id:$backup_path/$file_name" "$destination/site-backups/$file_name"
done < "$destination/new-files.list"

if [[ ! -s "$destination/new-files.list" ]]; then
  printf 'Bench reported no newly created backup files.\n' >&2
  exit 1
fi

cp "$ROOT_DIR/.env" "$destination/configuration/.env"
cp "$ROOT_DIR/apps.json" "$ROOT_DIR/compose.v17.yaml" "$destination/configuration/"
cp -a "$ROOT_DIR/vendor/zoho_invoice_sync" "$destination/configuration/"
cp "$ROOT_DIR/compose.yaml" "$destination/configuration/"
cp "$ROOT_DIR/overrides/compose.mariadb.yaml" "$ROOT_DIR/overrides/compose.redis.yaml" "$destination/configuration/"
chmod 600 "$destination/configuration/.env"

{
  printf 'Created UTC: %s\n' "$timestamp"
  printf 'Site: %s\n' "$site_name"
  printf 'Image: %s:%s\n' "$custom_image" "$custom_tag"
  printf '\nBench versions:\n'
  compose exec -T backend bench version
  printf '\nImage metadata:\n'
  docker image inspect "$custom_image:$custom_tag" --format 'ID={{.Id}} DIGEST={{json .RepoDigests}}'
} > "$destination/application-version.txt"

find "$destination" -type f -exec chmod 600 {} +
printf 'Backup created at %s\n' "$destination"
