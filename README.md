# Zoho Books to ERPNext Integration

<div align="center">
  <table>
    <tr>
      <td align="center" width="220"><img src="vendor/zoho_invoice_sync/zoho_invoice_sync/public/images/zoho-books-v4.svg" alt="Zoho Books logo" width="140" /></td>
      <td align="center" width="220"><strong>Connect securely</strong><br />Choose invoice dates<br />Preview and match records<br />Import drafts</td>
      <td align="center" width="220"><img src="docs/images/erpnext-logo.svg" alt="ERPNext logo" width="140" /></td>
    </tr>
    <tr>
      <td align="center"><strong>ZOHO BOOKS</strong></td>
      <td align="center">Review-first import</td>
      <td align="center"><strong>ERPNEXT</strong></td>
    </tr>
  </table>
</div>

Import Zoho Books invoices into ERPNext with date filters, preview, duplicate checks, customer and item matching, and draft Sales Invoices for review. The integration is a standard Frappe app and does not require Docker.

**Compatibility:** ERPNext/Frappe v16 and later. The app requires Python 3.10 or later. Use a staging site to validate before upgrading a production site to a new major ERPNext release.

## Import flow

```mermaid
flowchart LR
    A[Zoho Books invoices] --> B[OAuth connection]
    B --> C[Choose dates and statuses]
    C --> D[Preview and check duplicates]
    D --> E[Match Zoho customers and items]
    E --> F[Create draft Sales Invoices]
    F --> G[Review ERPNext drafts and import history]
```

The import is started by a user for a selected date range. It does not run as a continuous background sync. Payments, credit notes, and payment allocations are not imported.

## Install on an existing ERPNext server

Run these commands as the operating-system user that owns the Bench. Set `BENCH` to the path of your existing bench. The commands below use the site name `site1.local`; change it if your site uses a different name. The source checkout can live anywhere you choose.

```bash
BENCH=/path/to/frappe-bench
SOURCE_DIR=/path/to/Zoho-Books-Integration-with-ERPNext

git clone --depth 1 https://github.com/ERPNEXT-PAKISTAN/Zoho-Books-Integration-with-ERPNext.git "$SOURCE_DIR"
cp -a "$SOURCE_DIR/vendor/zoho_invoice_sync" "$BENCH/apps/zoho_invoice_sync"

cd "$BENCH"
./env/bin/pip install -e apps/zoho_invoice_sync
bench --site site1.local install-app zoho_invoice_sync
bench --site site1.local migrate
bench build --app zoho_invoice_sync
bench --site site1.local clear-cache
bench restart
```

If the app is already installed on the site, skip `install-app`. Repeat the site-specific commands for each site that should use the app. `bench restart` applies to a production bench managed by Bench/Supervisor; restart the relevant web, worker, and scheduler processes using your server's process manager.

For a Docker deployment, keep the app source in the persistent bench/apps mount or include it in the custom image. Installing it only in a disposable running container will lose the code when that container is replaced.

## Update an existing installation

Keep the repository checkout used for installation. Back up the ERPNext site and app folder first, then update the source and app files. The commands below use the site name `site1.local`; change it if your site uses a different name. This sync replaces the app's files, so keep custom changes in a separate app.

```bash
BENCH=/path/to/frappe-bench
SOURCE_DIR=/path/to/Zoho-Books-Integration-with-ERPNext

git -C "$SOURCE_DIR" pull --ff-only origin main
cp -a "$BENCH/apps/zoho_invoice_sync" "$BENCH/apps/zoho_invoice_sync.backup.$(date +%Y%m%d-%H%M%S)"
rsync -a --delete "$SOURCE_DIR/vendor/zoho_invoice_sync/" "$BENCH/apps/zoho_invoice_sync/"

cd "$BENCH"
./env/bin/pip install -e apps/zoho_invoice_sync
bench --site site1.local migrate
bench build --app zoho_invoice_sync
bench --site site1.local clear-cache
bench restart
```

If migration or the app update fails, restore the backed-up app folder and site backup, then restart the bench processes.

## Create Zoho API credentials

1. Open the [Zoho API Console](https://api-console.zoho.com/) and sign in with the Zoho account that can access the Books organization.
2. Create a **Self Client** for a private integration used with your own Zoho organization. A public integration for multiple Zoho customers needs Zoho's [server-based OAuth flow](https://www.zoho.com/developer/oauth/web-server-apps/overview.html).
3. In **Client Secret**, copy the **Client ID** and **Client Secret**. Keep both private.
4. Open **Generate Code** and enter these read-only scopes:

   ```text
   ZohoBooks.invoices.READ,ZohoBooks.contacts.READ,ZohoBooks.settings.READ
   ```

   These scopes allow the app to read invoices, customer/contact details, organizations, and item/settings data. The generated code is one-time and expires after the duration selected in the console (three minutes by default). Exchange it promptly.

5. Exchange the generated code for OAuth tokens. This example uses the Saudi Arabia data center. Enter the values at the prompts so the Client Secret and code are not saved in shell history:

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

   For a different Zoho data center, use its matching Accounts URL and choose the same data center in the settings. See Zoho's [Books OAuth documentation](https://www.zoho.com/books/api/v3/oauth/) for scope and regional endpoint details.

6. Copy the **`refresh_token`** from the JSON response into **Zoho Books Settings → Refresh Token**. Do not use the short-lived generated code or the one-hour `access_token` in that field. The app uses the refresh token to get new access tokens automatically.

## Configure and import

1. In ERPNext, open **Zoho Books Settings**. Enter the Client ID, Client Secret, Refresh Token, Organization ID, and Zoho data center. Secret fields are stored as encrypted Password fields.
2. Select **Test Connection** and confirm the configured Zoho Books organization is reachable.
3. In **Zoho Invoice Import Settings**, select the ERPNext company, defaults, tax mappings, statuses, and missing-record behavior.
4. Open the **Zoho Invoice Importer**, set a specific from/to date, and load the preview.
5. Review duplicate warnings and customer/item matches. Resolve missing links, then import. Imported invoices are drafts by default; review them in ERPNext before submitting.

Zoho access tokens expire after about one hour. Refresh tokens can obtain replacement access tokens and remain valid until revoked. See [Zoho's OAuth token guidance](https://www.zoho.com/books/api/v3/oauth/).
