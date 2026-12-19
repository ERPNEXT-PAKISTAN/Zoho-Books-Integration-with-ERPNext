ARG BASE_IMAGE
FROM ${BASE_IMAGE}

USER frappe
WORKDIR /home/frappe/frappe-bench

COPY --chown=frappe:0 vendor/offsite_backups/ apps/offsite_backups/
COPY --chown=frappe:0 vendor/raven/ apps/raven/
COPY vendor/raven-assets.json /tmp/raven-assets.json

RUN env/bin/python -m pip install --no-cache-dir -e apps/offsite_backups -e apps/raven && \
  env/bin/python -m pip check && \
  env/bin/python -c 'import json; from pathlib import Path; p=Path("assets/assets.json"); d=json.loads(p.read_text()); d.update(json.loads(Path("/tmp/raven-assets.json").read_text())); p.write_text(json.dumps(d, indent=2) + chr(10))' && \
  printf '\noffsite_backups\nraven\n' >> sites/apps.txt
