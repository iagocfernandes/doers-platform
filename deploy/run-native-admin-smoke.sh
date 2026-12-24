#!/bin/sh
# Fase 1 da administração nativa: roda backend.native_admin_smoke com o mesmo
# Python, site-packages e entrada (pm/_venv_entry.py) do broker de controle
# (deploy/run-control-broker.sh), mas num HERMES_HOME descartável em /tmp.
# Rode como steve-staging. Não abre rede, não inicia gateway nem inferência.
set -eu
app=${DOERS_APP:-/srv/doers/platform/app}
home=$(mktemp -u /tmp/doers-admin-native-XXXXXXXX)
trap 'rm -rf -- "$home"' EXIT
export HERMES_RUNTIME_DIR=/srv/doers/steve-runtime/tools
export LD_LIBRARY_PATH=/srv/doers/steve-runtime/os-libs/usr/lib/x86_64-linux-gnu
export HERMES_DISABLE_LAZY_INSTALLS=1
export PYTHONDONTWRITEBYTECODE=1
export TZ=America/Sao_Paulo
export PYTHONPATH="$app:/srv/doers/steve-runtime/source"
cd /srv/doers/steve-runtime/source
# O ambiente Python do Hermes fica dentro da casa real; só a leitura do caminho usa essa casa.
export HERMES_HOME=${DOERS_HERMES_HOME:-/srv/doers/steve}
control_python="$(/usr/bin/python3 -c 'from pathlib import Path; from pm.environments import project_python; print(project_python(Path.cwd()))')"
control_site="$(/usr/bin/python3 -c 'from pathlib import Path; from pm.environments import selected_venv, site_packages; print(site_packages(selected_venv(Path.cwd())))')"
export HOME="$home"
export HERMES_HOME="$home"
status=0
"$control_python" -S /srv/doers/steve-runtime/source/pm/_venv_entry.py "$control_site" -m backend.native_admin_smoke || status=$?
exit "$status"
