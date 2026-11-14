#!/bin/sh
set -eu
export HOME=/srv/doers/steve-linux-home
export HERMES_HOME=/srv/doers/steve
export HERMES_RUNTIME_DIR=/srv/doers/steve-runtime/tools
export LD_LIBRARY_PATH=/srv/doers/steve-runtime/os-libs/usr/lib/x86_64-linux-gnu
export HERMES_DISABLE_LAZY_INSTALLS=1
export PYTHONDONTWRITEBYTECODE=1
export TZ=America/Sao_Paulo
export PYTHONPATH=/srv/doers/platform/app:/srv/doers/steve-runtime/source
cd /srv/doers/steve-runtime/source
control_python="$(/usr/bin/python3 -c 'from pathlib import Path; from pm.environments import project_python; print(project_python(Path.cwd()))')"
control_site="$(/usr/bin/python3 -c 'from pathlib import Path; from pm.environments import selected_venv, site_packages; print(site_packages(selected_venv(Path.cwd())))')"
exec "$control_python" -S /srv/doers/steve-runtime/source/pm/_venv_entry.py "$control_site" -m backend.broker --bindings /srv/doers/platform/config/control-bindings.json --socket /run/doers-control/broker.sock --audit /srv/doers/platform/control/audit.sqlite
