#!/bin/bash
# One-version Hostinger maintenance. Recreates only the panel on apply or rollback.
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset DOCKER_HOST DOCKER_CONTEXT DOCKER_CONFIG COMPOSE_FILE COMPOSE_PROFILES COMPOSE_PROJECT_NAME

base=doers-platform:gustavo-screen-0e4d3c0355fc
base_id=sha256:8c6d6ec5680d18e67b2f2f874b3f54e8213dc373abd8327423549d89b5bee8df
base_src=17cbdd89d7fd118bb659804881f53329c039bb131331de8c5d5247a3bf23e242
target=doers-platform:steve-archived-agent-catalog-60d5af6
target_src=5666e855756b787242aa506208728a4a783dcd31840f0ade6e7bb88ec9801493
protected=(steve-gateway.service steve-whatsapp-voice.service doers-office.service doers-control.service doers-gustavo.service doers-integration-settings-f962982e.service doers-whatsapp-status.service)
root=/srv/doers/platform
release="$root/releases/steve-archived-agent-catalog-60d5af6"
compose="$root/compose.yml"
compose_sha=ec66a49d66707ad1dd37b947797f8671f2accd9b1f03b80b508b99ba447ac90e
container=doers-platform

abort() { printf '%s\n' "$*" >&2; exit 1; }
digest() { sha256sum "$1" | cut -d' ' -f1; }
docker() { /usr/bin/docker -H unix:///var/run/docker.sock "$@"; }
image() { docker image inspect --format '{{.Id}}' "$1"; }
running() { docker inspect --format '{{.Image}}' "$container"; }
runtime_src() { docker exec "$container" sha256sum /app/backend/platform.py | cut -d' ' -f1; }
snapshot() { systemctl show --no-pager -p Id -p ActiveState -p MainPID -p NRestarts -p ExecMainStartTimestampMonotonic "${protected[@]}"; }

trusted() {
    test -f "$1" && test ! -L "$1" && test "$(stat -c '%u' "$1")" = 0 || abort "Arquivo administrativo inválido $1"
    local permissions
    permissions=$(stat -c '%a' "$1")
    (( (8#$permissions & 8#022) == 0 )) || abort "Arquivo administrativo gravável $1"
}

switch_compose() {
    local temporary
    temporary=$(mktemp "$root/.steve-catalog-compose.XXXXXX")
    install -m 0600 -o root -g root "$1" "$temporary"
    mv -T -- "$temporary" "$compose"
}

recreate() {
    docker compose -p platform -f "$compose" up -d --no-deps --force-recreate --no-build --pull never panel >/dev/null
}

healthy() {
    local expected_id=$1 expected_src=$2
    for ((attempt=0; attempt<45; attempt++)); do
        health=$(docker inspect --format '{{.State.Health.Status}}' "$container" 2>/dev/null || true)
        if test "$health" = healthy; then
            test "$(running)" = "$expected_id" && test "$(runtime_src)" = "$expected_src" || return 1
            return 0
        fi
        test "$health" != unhealthy || return 1
        sleep 2
    done
    return 1
}

catalog_base() {
    test "$(digest "$compose")" = "$compose_sha" || abort 'Compose divergiu'
    test "$(image "$base")" = "$base_id" && test "$(running)" = "$base_id" ||
        abort 'Imagem ativa divergiu'
    test "$(runtime_src)" = "$base_src" || abort 'Código ativo divergiu'
}

check_release() {
    for artifact in before.yml after.yml image; do trusted "$release/$artifact"; done
    test "$(digest "$release/before.yml")" = "$compose_sha" || abort 'Backup do Compose divergiu'
    target_id=$(cat "$release/image")
    [[ "$target_id" =~ ^sha256:[a-f0-9]{64}$ ]] && test "$(image "$target")" = "$target_id" ||
        abort 'Identidade da candidata divergiu'
    test "$(image "$base")" = "$base_id" || abort 'Imagem de reversão divergiu'
}

test "$(id -u)" = 0 || abort 'Use a identidade administrativa da Hostinger'
test "$#" -ge 1 && test "$#" -le 2 || abort 'Uso: stage ARQUIVO | apply | rollback'
trusted "$compose"
exec 9>"$root/releases/.steve-whatsapp-release.lock"
flock -n 9 || abort 'Outra publicação está em andamento'

case "$1" in
    stage)
        test "$#" = 2 || abort 'Indique o arquivo platform.py validado'
        catalog_base
        test "$(digest "$2")" = "$target_src" || abort 'Payload fora da autorização'
        mkdir --mode=0700 -- "$release"
        install -m 0600 -- "$compose" "$release/before.yml"
        /usr/bin/python3 -I - "$release/before.yml" "$base" "$target" > "$release/after.yml" <<'PY'
from pathlib import Path
import sys
path, base, target = sys.argv[1:]
data = Path(path).read_bytes()
old, new = (f'    image: {tag}\n'.encode() for tag in (base, target))
if data.count(old) != 1:
    raise SystemExit('Linha de imagem perdeu unicidade')
sys.stdout.buffer.write(data.replace(old, new, 1))
PY
        mkdir --mode=0700 -- "$release/build"
        install -m 0644 -- "$2" "$release/build/platform.py"
        test "$(digest "$release/build/platform.py")" = "$target_src" || abort 'Payload mudou durante o estágio'
        printf 'FROM %s\nCOPY platform.py /app/backend/platform.py\n' "$base" > "$release/build/Dockerfile"
        docker build --pull=false --network=none --tag "$target" "$release/build" >/dev/null
        base_layers=$(docker image inspect --format '{{json .RootFS.Layers}}' "$base_id")
        target_layers=$(docker image inspect --format '{{json .RootFS.Layers}}' "$target")
        /usr/bin/python3 -I - "$base_layers" "$target_layers" <<'PY'
import json
import sys
base, target = map(json.loads, sys.argv[1:])
if len(target) != len(base) + 1 or target[:-1] != base:
    raise SystemExit('As camadas da candidata não identificam a base aprovada')
PY
        docker run --rm --pull=never --network=none --read-only --cap-drop=ALL --user=999:987 \
            --security-opt=no-new-privileges:true --entrypoint=python "$target" -B -c 'import backend.app'
        image "$target" > "$release/image"
        printf 'STAGED %s\n' "$(cat "$release/image")"
        ;;
    apply)
        test "$#" = 1 || abort 'Uso: apply'
        check_release
        catalog_base
        before=$(snapshot)
        switch_compose "$release/after.yml"
        if recreate && healthy "$target_id" "$target_src" && test "$(snapshot)" = "$before"; then
            printf 'APPLIED %s compose=%s\n' "$target_id" "$(digest "$compose")"
        else
            cmp -s "$compose" "$release/after.yml" || abort 'Compose mudou durante o apply. Inspecione antes de reverter.'
            switch_compose "$release/before.yml"
            recreate && healthy "$base_id" "$base_src" || abort 'Reversão automática pendente'
            abort 'A alteração falhou e a imagem anterior foi restaurada'
        fi
        ;;
    rollback)
        test "$#" = 1 || abort 'Uso: rollback'
        check_release
        active=$(running 2>/dev/null || true)
        test -z "$active" || test "$active" = "$target_id" || test "$active" = "$base_id" ||
            abort 'A imagem ativa pertence a outro release'
        if cmp -s "$compose" "$release/after.yml"; then
            switch_compose "$release/before.yml"
        else
            cmp -s "$compose" "$release/before.yml" || abort 'O Compose pertence a outro release'
        fi
        before=$(snapshot)
        test "$active" = "$base_id" || recreate
        healthy "$base_id" "$base_src" && test "$(snapshot)" = "$before" || abort 'Reversão precisa de conferência'
        printf 'ROLLED_BACK %s\n' "$base_id"
        ;;
    *)
        abort 'Uso: stage ARQUIVO | apply | rollback'
        ;;
esac
