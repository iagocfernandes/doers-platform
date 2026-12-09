#!/bin/sh
set -eu
export HOME=/srv/doers/steve-linux-home
export HERMES_HOME=/srv/doers/steve
export HERMES_RUNTIME_DIR=/srv/doers/steve-runtime/tools
export LD_LIBRARY_PATH=/srv/doers/steve-runtime/os-libs/usr/lib/x86_64-linux-gnu
export HERMES_DISABLE_LAZY_INSTALLS=1
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=/srv/doers/platform/app:/srv/doers/steve-runtime/source
cd /srv/doers/steve-runtime/source
office_python="$(/usr/bin/python3 -c 'from pathlib import Path; from pm.environments import project_python; print(project_python(Path.cwd()))')"
office_site="$(/usr/bin/python3 -c 'from pathlib import Path; from pm.environments import selected_venv, site_packages; print(site_packages(selected_venv(Path.cwd())))')"
exec "$office_python" -S /srv/doers/steve-runtime/source/pm/_venv_entry.py "$office_site" -m backend.office_actions \
  --config /srv/doers/platform/config/office-actions.json --database /srv/doers/platform/office/actions.sqlite \
  --socket /run/doers-office/broker.sock --connected-tools-socket /run/doers-office-tools/connected-tools.sock --connected-tools-peer-uid "$(id -u steve-staging)" \
  --integration-bindings /srv/doers/platform/config/agent-bindings.json
