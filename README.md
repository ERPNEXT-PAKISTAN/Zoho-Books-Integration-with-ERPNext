# ERPNext 17 Docker development stack

<p align="center">
  <img src="vendor/zoho_invoice_sync/zoho_invoice_sync/public/images/zoho-books-v4.svg" alt="Zoho Books" width="100" />
  &nbsp;&nbsp; <strong>→</strong> &nbsp;&nbsp;
  <img src="docs/images/erpnext-logo.svg" alt="ERPNext" width="100" />
  <br />
  <strong>Zoho Books invoice import into ERPNext</strong>
</p>

This is a separate Docker Compose project at `/home/frappe/erpnext-v17-docker`. It uses the official `frappe/frappe_docker` production stack, MariaDB 11.4, Redis 8.8, and custom image `erpnext-v17`. The site is `v17.localhost`, published only on `127.0.0.1:8017`.

The custom image contains ERPNext, HRMS, Payments, Webshop, Builder, Shop, Offsite Backups, Raven, and the local `zoho_invoice_sync` app. Raven is vendored at `fa25277d3010226ac48cb2cfd41723212592591d` with its prebuilt v16.63 assets; its AI integration is unavailable on Frappe 17 because Raven pulls OpenAI Agents versions that require either OpenAI 3 (incompatible with Frappe's LiteLLM pin) or an older `websockets` than Frappe 17 supports. Core Raven messaging remains available; no Raven Bot or AI Thread records exist in the supplied backup. Print Designer is excluded: it requires `python-barcode~=0.15.1`, conflicting with Frappe 17's `python-barcode~=0.16.1` pin, and its upstream repository is archived. Frappe's built-in Print Format Editor is available as an alternative.

Offsite Backups is vendored from the `develop` branch at commit `aeea38137deb6a38e4cf07962d3bda99e80f8fe2`. Its dependency ranges are adjusted in the image copy to respect Frappe 17's newer boto3 and Google API client requirements; the app Python code is unchanged.

## Version status

ERPNext 17 is not a stable release at this time. The image is built from the `develop` branches of Frappe, ERPNext, and HRMS and may change or break as upstream development continues. Do not use this stack for production data. Source branch commits can move; the built image is retained locally until deliberately updated.

## Start and manage

From any directory, run:

```bash
cd /home/frappe/erpnext-v17-docker
./scripts/start.sh
./scripts/status.sh
./scripts/logs.sh
./scripts/healthcheck.sh
./scripts/backup.sh
./scripts/stop.sh
./scripts/restart.sh
```

Open `http://localhost:8017` on the Ubuntu host. If testing from another computer, use an SSH tunnel rather than binding the development server to all interfaces:

```bash
ssh -L 8017:127.0.0.1:8017 frappe@YOUR_UBUNTU_HOST
```

Then open `http://localhost:8017` locally. The site header expected by the stack is `v17.localhost`. Administrator username is `Administrator`; the generated password is in the mode-600 `.env` file (`ADMIN_PASSWORD`). Keep that file private and do not paste it into chat.

## Data and backups

Compose uses project-scoped named volumes for the site files, MariaDB data, Redis queue, and logs. `./scripts/backup.sh` stores database/files backups and configuration under `backups/` with restrictive permissions. Copy backups off this host periodically. Restoring requires restoring the matching site backup and configuration, then running the appropriate `bench restore` command inside the backend container.

`./scripts/stop.sh` stops containers but preserves all data. Do not use `docker compose down -v` or prune volumes if you need this installation.

For restoration, first make a separate backup of the current site. From this directory, load the protected settings and stop web, worker, and scheduler activity while leaving the database and backend available:

```bash
set -a
source .env
set +a
docker compose --env-file .env -p erpnext-v17 -f compose.yaml -f overrides/compose.mariadb.yaml -f overrides/compose.redis.yaml -f compose.v17.yaml stop frontend websocket scheduler queue-short queue-long
docker cp backups/BACKUP_ID/site-backups/DATABASE.sql.gz erpnext-v17-backend-1:/tmp/restore.sql.gz
docker cp backups/BACKUP_ID/site-backups/PUBLIC_FILES.tar erpnext-v17-backend-1:/tmp/public.tar
docker cp backups/BACKUP_ID/site-backups/PRIVATE_FILES.tar erpnext-v17-backend-1:/tmp/private.tar
docker compose --env-file .env -p erpnext-v17 -f compose.yaml -f overrides/compose.mariadb.yaml -f overrides/compose.redis.yaml -f compose.v17.yaml exec backend bench --site v17.localhost restore /tmp/restore.sql.gz --with-public-files /tmp/public.tar --with-private-files /tmp/private.tar --db-root-password "$DB_PASSWORD"
docker compose --env-file .env -p erpnext-v17 -f compose.yaml -f overrides/compose.mariadb.yaml -f overrides/compose.redis.yaml -f compose.v17.yaml start frontend websocket scheduler queue-short queue-long
```

Restore the matching saved site config and Compose files as well; the site config contains the encryption key needed to decrypt stored credentials. Review Bench restore prompts and backup version compatibility before confirming. The restore workflow is documented but has not been run against this live site.

To remove only this project's containers and network while retaining its named data volumes, run `docker compose --env-file .env -p erpnext-v17 -f compose.yaml -f overrides/compose.mariadb.yaml -f overrides/compose.redis.yaml -f compose.v17.yaml down` from this directory. This leaves the volumes and local image intact. Do not add `-v` unless you intentionally want to permanently delete this ERPNext data.

## Development workflow

`./scripts/console.sh` opens a shell in the backend. From it, use `bench --site v17.localhost migrate`, `bench --site v17.localhost clear-cache`, `bench build`, or other normal Bench commands. To include another Frappe app reproducibly, add its Git URL and compatible `develop` branch to `apps.json`, then run `./scripts/update.sh`; that builds a new image, checks the core and bundled app versions, backs up first, and migrates. Do not install custom apps only into a running container because that change disappears when the image is replaced.

Shop is preview software and requires bench-wide `server_script_enabled` in this isolated single-site development project. The install enables it in this project's `common_site_config.json`; it does not affect the native v16 bench.

For VS Code or Codex, use Docker's Dev Containers/attach-to-running-container workflow for `erpnext-v17-backend-1`; the installation does not mount the native v16 bench or host application directories.

## Update

`./scripts/update.sh` first backs up, then builds a new candidate image from current development branches, checks that Frappe, ERPNext, and HRMS all report version 17, updates the image tag, and runs migration. Development branch updates can require manual intervention; inspect the backup before running.

The original upstream instructions are retained in `README.upstream.md`. The Compose files under this project are based on the official [`frappe/frappe_docker`](https://github.com/frappe/frappe_docker) project.


## Zoho Books invoice import

Open the **Zoho Books** module from the Desk launcher/sidebar. Enter OAuth Client ID, Client Secret, Refresh Token, organization ID, and data center in **Zoho Books Settings**. Frappe stores these values in encrypted Password fields. Set the ERPNext company, customer/item defaults, income/cost-center and VAT mappings, date/status scope, and missing-record behavior in **Zoho Invoice Import Settings**. Test the connection, choose the invoice date range, and preview before importing.

### How invoice import works

The importer requests invoices from Zoho Books for the selected dates and statuses. It checks for existing invoices, shows the Zoho customer and item details for review, and lets you link missing ERPNext customers or items before importing. Imports create draft Sales Invoices for review in ERPNext.

```mermaid
flowchart LR
    A[Zoho Books<br/>Invoices] -->|OAuth 2.0 and Books API| B[Zoho Invoice Importer]
    B --> C[Select date range<br/>and invoice statuses]
    C --> D[Check existing invoices<br/>and flag possible duplicates]
    D --> E[Preview customers and item rows<br/>match or create ERPNext records]
    E --> F[Import as draft Sales Invoices<br/>in ERPNext]
    F --> G[Review drafts and import history]
```

The import is user initiated and date scoped. It does not continuously sync in the background. Payments, credit notes, and payment allocations are not imported.

The importer fetches every Zoho result page for the date range and configured statuses. It skips Zoho invoice IDs/numbers already present in ERPNext and flags posted ERPNext invoices with the same customer, date, and total for explicit review. Imports are draft Sales Invoices by default; Zoho payments, credit notes, and payment allocations are not imported. If ERPNext calculates a total more than 0.05 away from Zoho in invoice currency, that invoice is rolled back and recorded as failed for review. Inspect drafts and the **Invoice Imports** history before enabling submission or posting further transactions. Backups include the custom app source.
