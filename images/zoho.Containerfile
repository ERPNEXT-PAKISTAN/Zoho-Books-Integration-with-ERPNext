ARG BASE_IMAGE=erpnext-v17:latest
FROM ${BASE_IMAGE}

USER root
COPY --chown=frappe:0 vendor/zoho_invoice_sync /home/frappe/frappe-bench/apps/zoho_invoice_sync

USER frappe
WORKDIR /home/frappe/frappe-bench
RUN uv pip install --python env/bin/python -e apps/zoho_invoice_sync && \
  env/bin/python -c 'from pathlib import Path; p=Path("sites/apps.txt"); lines=list(dict.fromkeys(x.strip() for x in p.read_text().splitlines() if x.strip())); lines.append("zoho_invoice_sync") if "zoho_invoice_sync" not in lines else None; p.write_text("\n".join(lines)+"\n")' && \
  ln -sfnT /home/frappe/frappe-bench/apps/zoho_invoice_sync/zoho_invoice_sync/public /home/frappe/frappe-bench/assets/zoho_invoice_sync
