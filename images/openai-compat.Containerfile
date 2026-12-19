ARG BASE_IMAGE
FROM ${BASE_IMAGE}

USER frappe

RUN /home/frappe/frappe-bench/env/bin/python -m pip uninstall -y raven openai-agents && \
  rm -rf /home/frappe/frappe-bench/apps/raven && \
  sed -i '/^raven$/d' /home/frappe/frappe-bench/sites/apps.txt && \
  /home/frappe/frappe-bench/env/bin/python -m pip install --no-cache-dir 'openai<3' && \
  /home/frappe/frappe-bench/env/bin/python -m pip check
