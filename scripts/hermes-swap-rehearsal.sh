#!/bin/bash
# Ensaio da troca do Hermes, da volta e de uma troca interrompida, com o mesmo
# script da janela, o instalador real do Hermes e pastas descartáveis.
# Só roda em Ubuntu descartável, como root:  sudo scripts/hermes-swap-rehearsal.sh
set -euo pipefail
[ "${GITHUB_ACTIONS:-}" = true ] || [ "${ENSAIO_DESCARTAVEL:-}" = sim ] || { echo "rode só em máquina descartável" >&2; exit 2; }
raiz=$(cd "$(dirname "$0")/.." && pwd)
export HERMES_BASE=/srv/ensaio/steve-runtime HERMES_CASA=/srv/ensaio/steve HERMES_CASA_LINUX=/srv/ensaio/casa HERMES_DONO=ensaio
ops=/srv/ensaio/ops/deploy/ops/trocar-hermes.sh
id ensaio >/dev/null 2>&1 || useradd --system --no-create-home ensaio
install -d -o ensaio -m 750 "$HERMES_BASE" "$HERMES_CASA_LINUX" && install -d -o ensaio -m 700 "$HERMES_CASA"
install -d /srv/ensaio/ops/deploy
cp -r "$raiz/deploy/ops" "$raiz/deploy/hermes_patches" /srv/ensaio/ops/deploy/
antiga=3b421578588243f920886e6fe79a6faa87ea026e

# A 0.23.1 nas mesmas pastas do servidor. O Python que a instala é o que ela mesma fixa.
semente=/srv/ensaio/semente
python3 -m pip install --quiet --break-system-packages 'uv==0.10.12'
UV_PYTHON_INSTALL_DIR=$semente uv python install --quiet 3.14
install -d "$HERMES_BASE/tools"
ln -s "$(ls -d $semente/cpython-3.14*/ | head -1)" "$HERMES_BASE/tools/python-semente"
chmod -R a+rX /srv/ensaio/semente /srv/ensaio/ops
HERMES_COMMIT=$antiga HERMES_VERSAO=0.23.1 HERMES_PONTE_SHA256=9cf724d7898165d8471739b11d5ec4aee49716e459fa7c2ecf7e1be2cda7c80e bash "$ops" preparar
rm -r "$HERMES_BASE/tools"
# O caminho do código define o ambiente: a antiga precisa nascer em `source`, como no servidor.
mv "$HERMES_BASE/source-0.23.1" "$HERMES_BASE/source"
mv "$HERMES_BASE/tools-0.23.1" "$HERMES_BASE/tools"
rm -rf "$HERMES_CASA/installs"
hermes() {
  runuser -u ensaio -- env -i HOME="$HERMES_CASA_LINUX" HERMES_HOME="$HERMES_CASA" HERMES_RUNTIME_DIR="$HERMES_BASE/tools" \
    XDG_CACHE_HOME="$HERMES_CASA/cache" HERMES_DISABLE_LAZY_INSTALLS=1 PYTHONDONTWRITEBYTECODE=1 PATH=/usr/local/bin:/usr/bin:/bin \
    API_SERVER_ENABLED=true API_SERVER_KEY=chave-ficticia-do-ensaio-0001 API_SERVER_PORT=18642 sh -c '
      cd "$1"; shift
      python=$(/usr/bin/python3 -c "from pathlib import Path; from pm.environments import project_python; print(project_python(Path.cwd()))")
      exec "$python" "$@"' sh "$HERMES_BASE/source" "$@"
}
(cd "$HERMES_BASE/source" && runuser -u ensaio -- env -i HOME="$HERMES_CASA_LINUX" HERMES_HOME="$HERMES_CASA" HERMES_RUNTIME_DIR="$HERMES_BASE/tools" \
  XDG_CACHE_HOME="$HERMES_CASA/cache" PATH=/usr/bin:/bin "$(ls -d "$HERMES_BASE"/tools/python-*/bin/python3 | tail -1)" -m pm.cli install --extra all --extra slack)

# Sobe o gateway pelo caminho do serviço, espera responder e confere a versão e as bibliotecas dos canais.
subir() {
  local esperada=$1 pid inicio=$SECONDS
  hermes -c 'import slack_bolt, mcp, googleapiclient, aiohttp, sys; print("ambiente", sys.prefix)'
  hermes -m hermes_cli.main --version | tee /tmp/versao; grep -q "$esperada" /tmp/versao
  hermes -m hermes_cli.main gateway run --external-supervisor > "/tmp/gateway-$esperada.log" 2>&1 & pid=$!
  until curl -fsS -m 3 http://127.0.0.1:18642/health >/dev/null 2>&1; do
    kill -0 $pid 2>/dev/null && [ $((SECONDS - inicio)) -lt 240 ] || { tail -60 "/tmp/gateway-$esperada.log"; exit 1; }
    sleep 1
  done
  echo "GATEWAY $esperada respondeu em $((SECONDS - inicio)) s"
  ! bash "$ops" voltar 2>/dev/null || { echo "a troca não percebeu o gateway no ar"; exit 1; }
  pkill -TERM -u ensaio -f 'gateway run' || true
  wait $pid || true
  for _ in $(seq 60); do pgrep -u ensaio >/dev/null || break; sleep 1; done
}

# Rotinas com programa próprio usam módulos do Hermes que mudaram de lugar na 1.0.
rotina() {
  install -d -o ensaio -m 700 "$HERMES_CASA/scripts"
  printf '%s\n' 'import sys' 'sys.path.insert(0, "/srv/ensaio/steve-runtime/source")' "$1" 'from tools import mcp_tool' \
    'from tools.mcp_oauth_manager import get_manager' 'print("rotina-ok")' > "$HERMES_CASA/scripts/rotina.py"
  hermes -c 'import hermes_bootstrap; from cron.scheduler_script import _run_job_script as r; print(r("rotina.py"))' 2>&1
}

subir 0.23.1
runuser -u ensaio -- find "$HERMES_CASA/installs" -maxdepth 1 -mindepth 1 > /tmp/chave-antiga
bash "$ops" preparar
bash "$ops" estado | tee /tmp/antes; grep -q '0.23.1' /tmp/antes
antes=$(find "$HERMES_BASE/source" "$HERMES_BASE/tools" "$(cat /tmp/chave-antiga)/environments" -type f -not -name '.install.lock' -print0 | sort -z | xargs -0 sha256sum | sha256sum)

inicio=$SECONDS; bash "$ops" trocar; echo "TROCA em $((SECONDS - inicio)) s"
inicio=$SECONDS; hermes -m hermes_cli.post_update --scope home; echo "ROTINA DE ATUALIZAÇÃO em $((SECONDS - inicio)) s"
subir 1.0.8
# Os serviços da plataforma leem o código pelo nome antigo e com o disco protegido, como em deploy/doers-office.service.
systemd-run --quiet --wait --pipe --uid=ensaio -p ProtectSystem=strict -p ProtectHome=yes -p NoNewPrivileges=yes -p ReadOnlyPaths="$HERMES_BASE/source" \
  -p ReadWritePaths="$HERMES_CASA" -p WorkingDirectory="$HERMES_BASE/source" -E HERMES_HOME="$HERMES_CASA" -E HERMES_RUNTIME_DIR="$HERMES_BASE/tools" \
  -E PYTHONDONTWRITEBYTECODE=1 sh -c 'exec "$(/usr/bin/python3 -c "from pathlib import Path; from pm.environments import project_python; print(project_python(Path.cwd()))")" -c "import hermes_bootstrap, hermes_state, mcp; print(\"servico-ok\", hermes_state.__file__)"' | grep servico-ok
rotina 'import hermes_bootstrap' | tee /tmp/rotina; grep -q rotina-ok /tmp/rotina
rotina '' | tail -1  # Só registra: sem a primeira linha, a importação pode falhar.
inicio=$SECONDS; bash "$ops" voltar; echo "VOLTA em $((SECONDS - inicio)) s"
depois=$(find "$HERMES_BASE/source" "$HERMES_BASE/tools" "$(cat /tmp/chave-antiga)/environments" -type f -not -name '.install.lock' -print0 | sort -z | xargs -0 sha256sum | sha256sum)
[ "$antes" = "$depois" ] || { echo "a versão anterior não voltou idêntica"; exit 1; }
subir 0.23.1

# Queda no meio da troca: só uma das duas pastas trocou de nome.
mv "$HERMES_BASE/source" "$HERMES_BASE/source-anterior"
bash "$ops" voltar | grep 0.23.1
bash "$ops" trocar
subir 1.0.8
echo "TROCA_HERMES_OK: preparar, trocar, voltar idêntico, queda no meio e trocar de novo"
