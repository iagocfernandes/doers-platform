#!/usr/bin/env bash
# Ensaio do p0_doers.py com systemd, Docker e Traefik reais, só com dados fictícios.
# Apenas para máquina descartável: cria /srv/doers e units. Nunca rode num servidor.
# Uso: sudo ensaio_p0.sh <repositório com histórico> <commit publicado> <imagem@digest> <arquivo de docker save>
set -euo pipefail
[ "${GITHUB_ACTIONS:-}" = true ] && [ ! -e /srv/doers ] || { echo 'recusado: não é uma máquina descartável'; exit 1; }
REPO=$1 COMMIT=$2 IMAGE=$3 ARCHIVE=$4 OLD=764e25d
P=/srv/doers/platform H=/srv/doers/steve-runtime/source U=/etc/systemd/system
ORG=f962982e-bb37-4799-9313-237e7f0a62fa AGENT=ba3b1d33-14d9-4b60-b155-5f915c1dc08c
CURRENT=doers.srv1954243.hstgr.cloud NEW=p0-doers.ensaio.test
SERVICES=(doers-control doers-office doers-provider-office)
git config --global --add safe.directory "$REPO"
step() { printf '\n== %s\n' "$*"; }

step 'conjunto antigo'
groupadd -o -g 987 steve-staging; useradd -o -u 999 -g 987 -M steve-staging
mkdir -p $P/{releases/velha,config,control,office,provider-office,p0} $H/pm /srv/doers/{steve/profiles/snoop,steve-linux-home} \
  /run/doers-integration-settings/$ORG
git -C "$REPO" archive $OLD | tar -x -C $P/releases/velha
ln -s releases/velha $P/app
/usr/bin/python3 -m venv $H/venv
$H/venv/bin/pip -q install -r "$REPO/backend/requirements.txt" pyyaml
# No lugar do Hermes: só o que os scripts de início usam para achar o Python.
touch $H/pm/__init__.py
cat > $H/pm/environments.py <<'PY'
from pathlib import Path
def selected_venv(root): return Path(root) / 'venv'
def project_python(root): return selected_venv(root) / 'bin/python'
def site_packages(venv): return next(venv.glob('lib/python3*/site-packages'))
PY
cat > $H/pm/_venv_entry.py <<'PY'
import runpy, sys
_, site, _, module, *rest = sys.argv
sys.path[0] = site
sys.argv = [module, *rest]
runpy.run_module(module, run_name='__main__', alter_sys=True)
PY
/usr/bin/python3 - $P/config $ORG $AGENT <<'PY'
import json, pathlib, sys
config, org, agent = pathlib.Path(sys.argv[1]), *sys.argv[2:]
ids, home = dict(organization_id=org, agent_id=agent), '/srv/doers/steve'
seeds = [dict(id=i, name=n, role='r', department='d') for i, n in (('default', 'Steve'), ('snoop', 'Snoop'))]
sockets = dict(broker_socket='/run/doers-control/broker.sock', office_socket='/run/doers-office/broker.sock',
               provider_socket='/run/doers-provider-office/provider.sock',
               integration_configuration_socket=f'/run/doers-integration-settings/{org}/broker.sock')
for name, data in {
    'agent-bindings.json': [dict(ids, **sockets), dict(ids, agent_id='c8e0c35f-ed61-45b7-aa73-f95f96608747',
                                                      broker_socket='/run/doers-assistant-pilot/control/broker.sock')],
    'control-bindings.json': [dict(ids, hermes_home=home, timezone='America/Sao_Paulo', office_profiles=seeds,
                                   profile_management=True)],
    'office-actions.json': dict(bindings=[dict(ids, profiles=['default'])], api_keys={'default': 'ficticia-' + '0' * 40},
                                port=8642, media_root='/srv/doers/platform/office/media',
                                profile_control_socket=sockets['broker_socket']),
    'provider-office-bindings.json': [dict(ids, hermes_home=home, allow_provider_changes=True)]}.items():
    (config / name).write_text(json.dumps(data))
PY
SUPABASE=$'DOERS_SUPABASE_URL=https://ensaio.supabase.co\nDOERS_SUPABASE_PUBLISHABLE_KEY=sb_publishable_ensaio'
printf 'DOERS_MODE=supabase\nDOERS_ALLOWED_HOSTS=%s,127.0.0.1\n%s\n' $CURRENT "$SUPABASE" > $P/config/platform.env
echo "$SUPABASE" > $P/config/provider-access.env
chown -R 999:987 /srv/doers/steve /srv/doers/steve-linux-home $P/{control,office,provider-office} /run/doers-integration-settings/$ORG
chgrp -R 987 $P/config; chmod 640 $P/config/*; chmod 750 $P/config
for unit in "${SERVICES[@]}"; do git -C "$REPO" show $OLD:deploy/$unit.service > $U/$unit.service; done
printf '[Service]\nUser=999\nEnvironment=DOERS_OFFICE_TOOLS_SOCKET=/run/doers-office/connected-tools.sock\nExecStart=/bin/sleep infinity\n' > $U/steve-gateway.service
printf '[Service]\nExecStart=/bin/sleep infinity\n' > $U/doers-gustavo.service
printf '[Service]\nExecStart=/bin/sh -c "sleep 1; exit 1"\nRestart=always\nRestartSec=3\nStartLimitIntervalSec=0\n' > $U/doers-provider-joao.service
systemctl daemon-reload
systemctl start "${SERVICES[@]}" steve-gateway doers-gustavo doers-provider-joao

step 'painel antigo e Traefik'
echo "127.0.0.1 $CURRENT $NEW" >> /etc/hosts
mkdir /etc/ensaio
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=ensaio -addext "subjectAltName=DNS:$CURRENT,DNS:$NEW" \
  -keyout /etc/ensaio/key.pem -out /etc/ensaio/cert.pem 2>/dev/null
cp /etc/ensaio/cert.pem /usr/local/share/ca-certificates/ensaio.crt; update-ca-certificates >/dev/null
printf 'tls:\n  stores:\n    default:\n      defaultCertificate: {certFile: /e/cert.pem, keyFile: /e/key.pem}\n' > /etc/ensaio/tls.yml
docker network create --subnet 172.16.1.0/24 --gateway 172.16.1.1 doers-platform >/dev/null
docker run -d --name traefik-traefik-1 --restart on-failure --network host -v /var/run/docker.sock:/var/run/docker.sock:ro -v /etc/ensaio:/e:ro traefik:v3 \
  --providers.docker --providers.docker.exposedbydefault=false --providers.file.filename=/e/tls.yml --entrypoints.websecure.address=:443 >/dev/null
docker build -q -f $P/releases/velha/deploy/Dockerfile -t painel-antigo $P/releases/velha >/dev/null
docker run -d --name doers-platform --user 999:987 --network doers-platform --env-file $P/config/platform.env \
  -e DOERS_AGENT_BINDINGS_FILE=/run/doers/agent-bindings.json -v $P/config/agent-bindings.json:/run/doers/agent-bindings.json:ro \
  -v /run/doers-control:/run/doers-control:ro -v /run/doers-office:/run/doers-office:ro \
  -v /run/doers-provider-office:/run/doers-provider-office:ro \
  -l traefik.enable=true -l "traefik.http.routers.atual.rule=Host(\`$CURRENT\`)" -l traefik.http.routers.atual.entrypoints=websecure \
  -l traefik.http.routers.atual.tls=true -l traefik.http.services.atual.loadbalancer.server.port=4188 painel-antigo >/dev/null

step "release $COMMIT"
# Como na VPS: a imagem chega por arquivo, sem credencial do registro, e mantém o digest.
docker load -q -i "$ARCHIVE"
docker image inspect --format '{{.Id}}' "$IMAGE"
mkdir -m 755 $P/releases/$COMMIT
git -C "$REPO" archive "$COMMIT" backend dist deploy | tar -x -C $P/releases/$COMMIT --no-same-owner
chmod -R u=rwX,go=rX $P/releases/$COMMIT
(cd "$REPO" && /usr/bin/python3 deploy/release/build_release.py --repo . --commit "$COMMIT" --panel-image "$IMAGE" --output $P/p0/release.json)

p0() { /usr/bin/python3 -IB "$REPO/deploy/deployer/p0_doers.py" "$1" --commit "$COMMIT" --host "${HOST_P0:-$NEW}" "${@:2}"; }
fails() { if "$@"; then echo 'ERRO: deveria ter parado'; exit 1; fi; }
state() { # O que a volta precisa devolver igual.
  /usr/bin/python3 - $P $AGENT <<'PY'
import glob, sqlite3, sys
db = sqlite3.connect(f'file:{sys.argv[1]}/control/profiles-{sys.argv[2]}.sqlite?mode=ro', uri=True)
print('perfis', sorted(db.execute('SELECT scope,id,metadata FROM agent_profile_records')))
PY
  readlink $P/app; find $U -name 'zz-p0-*'; docker ps --format '{{.Names}}' | sort
  systemctl show steve-gateway doers-gustavo -p MainPID; stat -c 'provedor %i' /run/doers-provider-office
}
# Encadeado com &&: dentro de uma condição o bash ignora o `set -e`.
panel_sees() { # O painel atual ainda alcança os três serviços pelos diretórios que já tinha montado.
  docker exec doers-platform python -c "import socket
for p in ('control/broker','office/broker','provider-office/provider'):
    s = socket.socket(socket.AF_UNIX); s.connect(f'/run/doers-{p}.sock')" &&
  curl -fsS -H 'X-Doers-Client: panel' https://$CURRENT/api/health >/dev/null && echo 'painel atual atende'
}
returned() { diff /tmp/antes <(state) && panel_sees && echo 'VOLTA CONFERIDA'; }

for _ in $(seq 40); do panel_sees 2>/dev/null && break; sleep 2; done
panel_sees; state > /tmp/antes; cat /tmp/antes

step 'conferir e simular não mudam nada'
p0 conferir; p0 aplicar; returned

step 'troca'
p0 aplicar --executar; panel_sees
curl -fsS -H 'X-Doers-Client: panel' https://$NEW/api/health; echo
/usr/bin/setpriv --reuid 999 --regid 987 --clear-groups /usr/bin/python3 -c "import socket;socket.socket(socket.AF_UNIX).connect('/run/doers-office/connected-tools.sock')"
fails p0 aplicar --executar

step 'queda abrupta dos três serviços durante o P0'
systemctl kill --signal=KILL "${SERVICES[@]}"
sleep 12; systemctl is-active "${SERVICES[@]}"; panel_sees

step 'volta interrompida e repetida'
p0 reverter
(p0 reverter --executar & pid=$!; sleep 16; pkill -KILL -f 'p0_doers.py reverter' || true; wait $pid || true)
[ ! -e $P/p0/antes.json ] || p0 reverter --executar
returned

step 'segunda troca, com painel sem saúde'
HOST_P0=sem-endereco.ensaio.test fails p0 aplicar --executar
HOST_P0=sem-endereco.ensaio.test p0 reverter --executar
returned
echo 'ENSAIO OK'
