#!/bin/sh
# Prova a regra num network namespace descartável: root e uid 999 conectam,
# outro usuário recebe reset. Precisa de root (CI usa sudo).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
exec unshare --net sh -eu -c '
ip link set lo up
nft -f "$1"
python3 -c "
import socket, time
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind((\"127.0.0.1\", 3000)); s.listen(8); time.sleep(30)" &
server=$!
trap "kill $server 2>/dev/null || true" EXIT
probe="import socket,sys
try: socket.create_connection((\"127.0.0.1\", 3000), timeout=2).close()
except OSError: sys.exit(1)"
for _ in 1 2 3 4 5 6 7 8 9 10; do python3 -c "$probe" && break; sleep 0.2; done
python3 -c "$probe" || { echo "root não conectou" >&2; exit 1; }
setpriv --reuid=999 --regid=999 --clear-groups python3 -c "$probe" || { echo "uid 999 não conectou" >&2; exit 1; }
if setpriv --reuid=65534 --regid=65534 --clear-groups python3 -c "$probe"; then
  echo "uid 65534 conectou na porta 3000" >&2; exit 1
fi
# Outras portas continuam livres para qualquer usuário.
python3 -c "
import socket; s=socket.socket(); s.bind((\"127.0.0.1\", 3001)); s.listen(1); import time; time.sleep(5)" &
sleep 0.5
setpriv --reuid=65534 --regid=65534 --clear-groups python3 -c "import socket; socket.create_connection((\"127.0.0.1\", 3001), timeout=2).close()"
# Recarregar é idempotente.
nft -f "$1"
test "$(nft list table inet doers_loopback_guard | grep -c "dport 3000")" = 1
echo "loopback guard ok"
' sh "$here/doers-loopback-guard.nft"
