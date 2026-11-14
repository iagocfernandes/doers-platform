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
provider_python="$(/usr/bin/python3 -c 'from pathlib import Path; from pm.environments import project_python; print(project_python(Path.cwd()))')"
provider_site="$(/usr/bin/python3 -c 'from pathlib import Path; from pm.environments import selected_venv, site_packages; print(site_packages(selected_venv(Path.cwd())))')"
exec "$provider_python" -S /srv/doers/steve-runtime/source/pm/_venv_entry.py "$provider_site" -m backend.office_provider_service \
  --bindings /srv/doers/platform/config/provider-office-bindings.json \
  --socket /run/doers-provider-office/provider.sock \
  --audit-directory /srv/doers/platform/provider-office \
  --control-socket /run/doers-control/broker.sock --peer-uid 999 \
  --source /srv/doers/steve-runtime/source --python "$provider_python" \
  --supabase-url "$DOERS_SUPABASE_URL" --publishable-key "$DOERS_SUPABASE_PUBLISHABLE_KEY"
