# Zoho Books to ERPNext Integration

<div align="center">
  <table>
    <tr>
      <td align="center" width="220"><img src="vendor/zoho_invoice_sync/zoho_invoice_sync/public/images/zoho-books-v4.svg" alt="Zoho Books logo" width="140" /></td>
      <td align="center" width="220"><strong>OAuth 2.0</strong><br />Select dates<br />Preview and map<br />Import as draft</td>
      <td align="center" width="220"><img src="docs/images/erpnext-logo.svg" alt="ERPNext logo" width="140" /></td>
    </tr>
    <tr>
      <td align="center"><strong>ZOHO BOOKS</strong></td>
      <td align="center">Invoice import flow</td>
      <td align="center"><strong>ERPNEXT</strong></td>
    </tr>
  </table>
  <strong>Review Zoho invoices, match records, then create ERPNext draft Sales Invoices.</strong>
</div>

This repository contains the `zoho_invoice_sync` Frappe app and an optional Docker Compose deployment example. The app is designed for ERPNext/Frappe v16 and v17+; it is not limited to Docker. The Docker example in this repository currently runs ERPNext 17 on the `develop` branches.

Import Zoho Books invoices by date range, preview and match customers/items, detect existing invoices, and create draft Sales Invoices for review in ERPNext. The included Docker deployment is one way to run the app, not a requirement.

**Quick links:** [Create Zoho API credentials](#create-zoho-api-credentials) · [See the import flow](#how-invoice-import-works) · [Run the Docker example](#docker-example-start-and-manage)

The included deployment lives at `/home/frappe/erpnext-v17-docker`. It uses the official `frappe/frappe_docker` production stack, MariaDB 11.4, Redis 8.8, and the custom `erpnext-v17` image. The site is `v17.localhost`, published only on `127.0.0.1:8017`.

The custom image contains ERPNext, HRMS, Payments, Webshop, Builder, Shop, Offsite Backups, Raven, and the local `zoho_invoice_sync` app. Raven is vendored at `fa25277d3010226ac48cb2cfd41723212592591d` with its prebuilt v16.63 assets; its AI integration is unavailable on Frappe 17 because Raven pulls OpenAI Agents versions that require either OpenAI 3 (incompatible with Frappe's LiteLLM pin) or an older `websockets` than Frappe 17 supports. Core Raven messaging remains available; no Raven Bot or AI Thread records exist in the supplied backup. Print Designer is excluded: it requires `python-barcode~=0.15.1`, conflicting with Frappe 17's `python-barcode~=0.16.1` pin, and its upstream repository is archived. Frappe's built-in Print Format Editor is available as an alternative.

Offsite Backups is vendored from the `develop` branch at commit `aeea38137deb6a38e4cf07962d3bda99e80f8fe2`. Its dependency ranges are adjusted in the image copy to respect Frappe 17's newer boto3 and Google API client requirements; the app Python code is unchanged.

## Docker example version status

ERPNext 17 is not a stable release at this time. The image is built from the `develop` branches of Frappe, ERPNext, and HRMS and may change or break as upstream development continues. Do not use this stack for production data. Source branch commits can move; the built image is retained locally until deliberately updated.

## Docker example: start and manage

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

## Docker example: update

`./scripts/update.sh` first backs up, then builds a new candidate image from current development branches, checks that Frappe, ERPNext, and HRMS all report version 17, updates the image tag, and runs migration. Development branch updates can require manual intervention; inspect the backup before running.

The original upstream instructions are retained in `README.upstream.md`. The Compose files under this project are based on the official [`frappe/frappe_docker`](https://github.com/frappe/frappe_docker) project.


## Zoho Books invoice import

Open the **Zoho Books** module from the Desk launcher/sidebar. Enter OAuth Client ID, Client Secret, Refresh Token, organization ID, and data center in **Zoho Books Settings**. Frappe stores these values in encrypted Password fields. Set the ERPNext company, customer/item defaults, income/cost-center and VAT mappings, date/status scope, and missing-record behavior in **Zoho Invoice Import Settings**. Test the connection, choose the invoice date range, and preview before importing.

### Create Zoho API credentials

1. Sign in to the [Zoho API Console](https://api-console.zoho.com/) with the Zoho account that has access to your Zoho Books organization. Create a **Self Client** for a private integration used with your own Zoho organization. If you are building a public integration for multiple Zoho customers, use Zoho's server-based OAuth flow instead.
2. In the client's **Client Secret** tab, copy the **Client ID** and **Client Secret**. Keep the secret private.
3. Open **Generate Code** and enter these read-only scopes:

   ```text
   ZohoBooks.invoices.READ,ZohoBooks.contacts.READ,ZohoBooks.settings.READ
   ```

   These allow the importer to read invoices, customer/contact details, organization information, and item/settings data. The code is one-time; its default expiry is three minutes, and you can select a different duration in the console. Enter a description and exchange the code promptly after generating it.

4. Exchange the generated code for a refresh token. For a Saudi Arabia Zoho account, run this in a private terminal. Enter each value when prompted; the client secret and one-time code are not added to shell history:

   ```bash
   read -r -p "Client ID: " ZOHO_CLIENT_ID
   read -r -s -p "Client Secret: " ZOHO_CLIENT_SECRET; echo
   read -r -s -p "Generated code: " ZOHO_CODE; echo
   curl --fail-with-body --silent --show-error --request POST \
     'https://accounts.zoho.sa/oauth/v2/token' \
     --data-urlencode 'grant_type=authorization_code' \
     --data-urlencode "client_id=$ZOHO_CLIENT_ID" \
     --data-urlencode "client_secret=$ZOHO_CLIENT_SECRET" \
     --data-urlencode "code=$ZOHO_CODE"
   unset ZOHO_CLIENT_ID ZOHO_CLIENT_SECRET ZOHO_CODE
   ```

   For another Zoho data center, use its matching Accounts URL and select the same data center in **Zoho Books Settings**. Zoho's [OAuth guide](https://www.zoho.com/books/api/v3/oauth/) describes Self Client token generation and data-center-specific endpoints.

5. From the JSON response, copy the **`refresh_token`** into **Zoho Books Settings → Refresh Token**. Do not paste the short-lived generated code or the one-hour `access_token` there. The app uses the refresh token to request access tokens automatically. Store the Client ID, Client Secret, and Refresh Token in the encrypted settings fields; never commit or share them.
6. Enter your Zoho Books **Organization ID**, choose the account's data center, save the settings, and run **Test Connection**. Then set the import defaults, choose a date range, preview the invoices, and import.

Zoho access tokens last about one hour; the refresh token is used to obtain replacements and remains valid until revoked. See [Zoho's OAuth token lifetime and refresh-token guidance](https://www.zoho.com/books/api/v3/oauth/).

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
