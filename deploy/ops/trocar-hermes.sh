#!/bin/bash
# Troca a versão do Hermes da Doers por atalho, com a anterior guardada ao lado.
# Roteiro: docs/operacao/janelas/atualizacao-hermes-1.0.8.md
#
#   preparar  baixa e instala a versão nova em pastas próprias; o agente segue no ar
#   trocar    com tudo parado, aponta `source` e `tools` para a versão nova
#   voltar    com tudo parado, devolve as pastas anteriores ao lugar
#   estado    mostra o que está valendo, sem mudar nada
#
# O Hermes escolhe o ambiente Python pelo caminho real do código. Por isso cada
# versão tem o seu, e a pasta anterior volta a valer quando recupera o nome.
set -euo pipefail

COMMIT=${HERMES_COMMIT:-a6a705983d77be85fa50121eb5f7768f4f6c321d}
VERSAO=${HERMES_VERSAO:-1.0.8}
PONTE=${HERMES_PONTE_SHA256:-b4f0ae20b022a6a7fb563adc6a263d5be053c71cd7851237c71506661914488e}
BASE=${HERMES_BASE:-/srv/doers/steve-runtime}
CASA=${HERMES_CASA:-/srv/doers/steve}
CASA_LINUX=${HERMES_CASA_LINUX:-/srv/doers/steve-linux-home}
DONO=${HERMES_DONO:-steve-staging}
AJUSTE=$(cd "$(dirname "$0")/../hermes_patches/whatsapp-reacoes" && pwd)

parar() { echo "PAROU: $*" >&2; exit 1; }

# Roda como o dono do agente, com o ambiente do serviço e sem herdar mais nada.
como_dono() {
  local tools=$1; shift
  local prefixo=()
  [ "$(id -un)" = "$DONO" ] || prefixo=(runuser -u "$DONO" --)
  ${prefixo[@]+"${prefixo[@]}"} env -i HOME="$CASA_LINUX" HERMES_HOME="$CASA" HERMES_RUNTIME_DIR="$tools" \
    XDG_CACHE_HOME="$CASA/cache" LD_LIBRARY_PATH="$BASE/os-libs/usr/lib/x86_64-linux-gnu" \
    PYTHONDONTWRITEBYTECODE=1 UV_NO_CONFIG=1 LANG=C.UTF-8 PATH=/usr/local/bin:/usr/bin:/bin "$@"
}

ambiente() { (cd "$1" && como_dono "$2" /usr/bin/python3 -c \
  'from pathlib import Path; from pm.environments import project_python; print(project_python(Path.cwd()))'); }

ninguem_usando() {
  local pid alvo
  for pid in /proc/[0-9]*; do
    alvo=$(readlink "$pid/cwd" 2>/dev/null || true; tr '\0' ' ' < "$pid/cmdline" 2>/dev/null || true)
    [ "${pid#/proc/}" = "$$" ] && continue
    case $alvo in *"$BASE/source"*|*"$BASE/tools"*|*"$CASA/installs/"*) parar "ainda em uso pelo processo ${pid#/proc/}";; esac
  done
}

preparar() {
  local codigo=$BASE/source-$VERSAO tools=$BASE/tools-$VERSAO python
  [ ! -e "$codigo" ] && [ ! -e "$tools" ] || parar "a versão $VERSAO já foi preparada; apague as pastas dela para refazer"
  python=$(ls -d "$BASE"/tools/python-*/bin/python3 | tail -1)
  # O git confere o conteúdo pelo próprio commit.
  como_dono "$tools" git init -q "$codigo"
  como_dono "$tools" git -C "$codigo" fetch -q --depth 1 https://github.com/NousResearch/hermes-agent.git "$COMMIT"
  como_dono "$tools" git -C "$codigo" -c advice.detachedHead=false checkout -q FETCH_HEAD
  [ "$(como_dono "$tools" git -C "$codigo" rev-parse HEAD)" = "$COMMIT" ] || parar "o código baixado não é o commit pedido"
  como_dono "$tools" rm -rf "$codigo/.git"
  (cd "$codigo" && como_dono "$tools" "$python" scripts/write_install_stamp.py --output install-stamp.json \
    --commit "$COMMIT" --base-version "$VERSAO" --display-version "$VERSAO" --distance 0 --source local --update-mechanism external)
  (cd "$codigo" && como_dono "$tools" "$python" -m pm.cli install --extra all --extra slack --without chromium)
  como_dono "$tools" git -C "$codigo" apply --unsafe-paths --directory="$codigo" - < "$AJUSTE/bridge.patch" 2>/dev/null ||
    (cd "$codigo" && como_dono "$tools" patch -s -p1 < "$AJUSTE/bridge.patch")
  como_dono "$tools" tee "$codigo/scripts/whatsapp-bridge/addressed_reactions.js" < "$AJUSTE/addressed_reactions.js" >/dev/null
  echo "$PONTE  $codigo/scripts/whatsapp-bridge/bridge.js" | sha256sum -c --quiet || parar "o ajuste da ponte não ficou como o provado"
  local node; node=$(ls -d "$tools"/node-*/bin | tail -1)
  (cd "$codigo/scripts/whatsapp-bridge" && como_dono "$tools" env PATH="$node:/usr/bin:/bin" npm ci --ignore-scripts --no-audit --no-fund)
  como_dono "$tools" "$(ambiente "$codigo" "$tools")" -c 'import slack_bolt, mcp, googleapiclient, aiohttp'
  echo "PREPARADO: $VERSAO em $codigo"
}

trocar() {
  [ -d "$BASE/source-$VERSAO" ] && [ -d "$BASE/tools-$VERSAO" ] || parar "falta preparar a versão $VERSAO"
  [ -d "$BASE/source" ] && [ ! -L "$BASE/source" ] && [ ! -L "$BASE/tools" ] || parar "já existe uma troca em vigor"
  [ ! -e "$BASE/source-anterior" ] && [ ! -e "$BASE/tools-anterior" ] || parar "sobrou uma pasta anterior"
  ninguem_usando
  local nome
  for nome in source tools; do
    mv -T "$BASE/$nome" "$BASE/$nome-anterior"
    ln -s "$nome-$VERSAO" "$BASE/$nome"
  done
  estado
}

# Pode ser repetido: também conserta uma troca que parou no meio.
voltar() {
  ninguem_usando
  local nome
  for nome in source tools; do
    [ -d "$BASE/$nome-anterior" ] || continue
    [ ! -L "$BASE/$nome" ] || rm "$BASE/$nome"
    [ ! -e "$BASE/$nome" ] || parar "$BASE/$nome não é atalho"
    mv -T "$BASE/$nome-anterior" "$BASE/$nome"
  done
  estado
}

estado() {
  echo "source -> $(readlink -f "$BASE/source")"
  echo "tools  -> $(readlink -f "$BASE/tools")"
  echo "python -> $(ambiente "$BASE/source" "$BASE/tools")"
  grep -o '"baseVersion": "[^"]*"' "$BASE/source/install-stamp.json"
}

case ${1:-} in preparar|trocar|voltar|estado) "$1";; *) sed -n '2,12p' "$0"; exit 2;; esac
