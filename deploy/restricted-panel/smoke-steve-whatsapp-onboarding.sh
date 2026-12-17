#!/usr/bin/env bash
# Disposable GitHub-hosted Ubuntu smoke for the native WhatsApp activation units.
#
# This deliberately exercises only the no-candidate reconciliation path. It installs
# and starts the real root activation worker and timer with an empty fake session,
# while never installing or starting the pairing worker. Therefore it proves systemd
# loading, sandbox startup, manifest/version validation, root execution, timer
# recurrence, and no-op behavior with zero QR; it does not prove pairing or cutover.
set -Eeuo pipefail

readonly ACTIVATION_SERVICE='doers-whatsapp-native-activation.service'
readonly ACTIVATION_TIMER='doers-whatsapp-native-activation.timer'
readonly PAIRING_SERVICE='doers-whatsapp-native-pairing.service'
readonly STATUS_SERVICE='doers-whatsapp-status.service'
readonly GATEWAY_SERVICE='steve-gateway.service'
readonly RELEASE_DIR='/usr/local/lib/doers-whatsapp-activation'
readonly MANIFEST='/etc/doers/whatsapp-native-pairing-cutover.json'
readonly STEVE_HOME='/srv/doers/steve'
readonly SESSION_PARENT='/srv/doers/steve/platforms/whatsapp'
readonly SESSION='/srv/doers/steve/platforms/whatsapp/session'
readonly ACTIVATION_STATE='/var/lib/doers-whatsapp-native-activation'
readonly OWNERSHIP_MARKER='.doers-ci-systemd-smoke-owned'

fail() {
  printf 'systemd onboarding smoke: %s\n' "$1" >&2
  exit 1
}

[[ ${GITHUB_ACTIONS:-} == 'true' ]] || fail 'GITHUB_ACTIONS=true is required'
[[ ${DOERS_EPHEMERAL_SYSTEMD_SMOKE:-} == '1' ]] || fail 'explicit ephemeral-smoke opt-in is required'
[[ ${DOERS_CI_RUNNER_ENVIRONMENT:-} == 'github-hosted' ]] || fail 'a GitHub-hosted runner is required'
[[ ${DOERS_CI_RUNNER_OS:-} == 'Linux' ]] || fail 'a Linux runner is required'
[[ $(uname -s) == 'Linux' ]] || fail 'Linux is required'
[[ ${EUID} -eq 0 ]] || fail 'the smoke must be invoked by sudo/root'
[[ $(ps -p 1 -o comm= | tr -d '[:space:]') == 'systemd' ]] || fail 'systemd must be PID 1'
[[ ${RUNNER_TEMP:-} == /home/runner/work/_temp* ]] || fail 'unexpected hosted-runner temporary directory'
[[ ${GITHUB_SHA:-} =~ ^[0-9a-f]{40}$ ]] || fail 'a full GitHub source revision is required'

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
repo=$(cd -- "$script_dir/../.." && pwd -P)
[[ ${GITHUB_WORKSPACE:-} == /* ]] || fail 'GITHUB_WORKSPACE must be absolute'
workspace=$(cd -- "$GITHUB_WORKSPACE" && pwd -P)
[[ $repo == "$workspace" ]] || fail 'the smoke script must run from the checked-out workspace'

created_etc_doers=0
created_srv_doers=0

unit_load_state() {
  systemctl show "$1" --property=LoadState --value 2>/dev/null || printf 'not-found\n'
}

for unit in "$ACTIVATION_SERVICE" "$ACTIVATION_TIMER" "$PAIRING_SERVICE" "$STATUS_SERVICE" "$GATEWAY_SERVICE"; do
  [[ $(unit_load_state "$unit") == 'not-found' ]] || fail "refusing to replace existing unit $unit"
done

for path in "$RELEASE_DIR" "$MANIFEST" "$STEVE_HOME" "$ACTIVATION_STATE"; do
  [[ ! -e $path && ! -L $path ]] || fail "refusing to reuse existing path $path"
done

cleanup() {
  local status=$?
  trap - EXIT INT TERM
  systemctl stop "$ACTIVATION_TIMER" "$ACTIVATION_SERVICE" >/dev/null 2>&1 || true
  systemctl disable "$ACTIVATION_TIMER" >/dev/null 2>&1 || true
  rm -f -- "/etc/systemd/system/$ACTIVATION_TIMER" "/etc/systemd/system/$ACTIVATION_SERVICE"
  systemctl daemon-reload >/dev/null 2>&1 || true
  systemctl reset-failed "$ACTIVATION_SERVICE" >/dev/null 2>&1 || true

  rm -f -- "$MANIFEST"
  if [[ -d $ACTIVATION_STATE && ! -L $ACTIVATION_STATE ]]; then
    rmdir -- "$ACTIVATION_STATE" 2>/dev/null || true
  fi
  if [[ -f $STEVE_HOME/$OWNERSHIP_MARKER && ! -L $STEVE_HOME ]]; then
    rm -rf -- "$STEVE_HOME"
    if (( created_srv_doers )); then
      rmdir -- /srv/doers 2>/dev/null || true
    fi
  fi
  if [[ -f $RELEASE_DIR/$OWNERSHIP_MARKER && ! -L $RELEASE_DIR ]]; then
    rm -rf -- "$RELEASE_DIR"
  fi
  if (( created_etc_doers )); then
    rmdir -- /etc/doers 2>/dev/null || true
  fi
  exit "$status"
}
trap cleanup EXIT INT TERM

install -d -o root -g root -m 0755 "$RELEASE_DIR/backend" "$RELEASE_DIR/deploy"
install -o root -g root -m 0600 /dev/null "$RELEASE_DIR/$OWNERSHIP_MARKER"
while IFS= read -r -d '' source; do
  relative=${source#"$repo/"}
  install -o root -g root -m 0644 "$source" "$RELEASE_DIR/$relative"
done < <(find "$repo/backend" "$repo/deploy" -maxdepth 1 -type f -name '*.py' -print0)
printf '%s\n' "$GITHUB_SHA" >"$RELEASE_DIR/SMOKE_VERSION"
chmod 0644 "$RELEASE_DIR/SMOKE_VERSION"

[[ ! -L /srv/doers ]] || fail '/srv/doers must not be a symlink'
if [[ ! -d /srv/doers ]]; then
  created_srv_doers=1
  install -d -o root -g root -m 0755 /srv/doers
fi
install -d -o root -g root -m 0755 "$STEVE_HOME"
install -o root -g root -m 0600 /dev/null "$STEVE_HOME/$OWNERSHIP_MARKER"
install -d -o 999 -g 999 -m 0700 "$SESSION_PARENT" "$SESSION"

[[ ! -L /etc/doers ]] || fail '/etc/doers must not be a symlink'
if [[ ! -d /etc/doers ]]; then
  created_etc_doers=1
  install -d -o root -g root -m 0755 /etc/doers
fi
version_sha256=$(sha256sum "$RELEASE_DIR/SMOKE_VERSION" | awk '{print $1}')
cat >"$MANIFEST" <<EOF
{"schema":1,"organization_id":"f962982e-bb37-4799-9313-237e7f0a62fa","agent_id":"ba3b1d33-14d9-4b60-b155-5f915c1dc08c","session":"$SESSION","gateway_state":"$STEVE_HOME/gateway_state.json","port":3000,"bridge_script_hash":"0000000000000000","version_file":"$RELEASE_DIR/SMOKE_VERSION","version_sha256":"$version_sha256"}
EOF
chown root:root "$MANIFEST"
chmod 0600 "$MANIFEST"

# Import the exact installed worker under the same interpreter and isolation flags as systemd.
(cd "$RELEASE_DIR" && /usr/bin/python3 -EsB -c 'import deploy.whatsapp_native_pairing_activation')

install -o root -g root -m 0644 "$repo/deploy/$ACTIVATION_SERVICE" "/etc/systemd/system/$ACTIVATION_SERVICE"
install -o root -g root -m 0644 "$repo/deploy/$ACTIVATION_TIMER" "/etc/systemd/system/$ACTIVATION_TIMER"
systemctl daemon-reload

# Validate all onboarding units. Only activation.service and its timer are installed.
systemd-analyze verify \
  "$repo/deploy/$ACTIVATION_SERVICE" \
  "$repo/deploy/$ACTIVATION_TIMER" \
  "$repo/deploy/$PAIRING_SERVICE" \
  "$repo/deploy/whatsapp-status.service"

[[ $(unit_load_state "$PAIRING_SERVICE") == 'not-found' ]] || fail 'pairing service was unexpectedly installed'
[[ $(unit_load_state "$STATUS_SERVICE") == 'not-found' ]] || fail 'status service was unexpectedly installed'
systemctl is-enabled --quiet "$ACTIVATION_TIMER" && fail 'activation timer must not be enabled by the smoke'

# An inactive oneshot unit may be unloaded right after it exits, which resets its
# ExecMain* properties. Count systemd's own journal records per invocation instead.
activation_runs() {
  journalctl --no-pager --output=export _PID=1 UNIT="$ACTIVATION_SERVICE" 2>/dev/null |
    sed -n 's/^INVOCATION_ID=//p' | sort -u | wc -l
}
wait_runs_above() {
  local floor=$1 deadline=$((SECONDS + $2)) count
  count=$(activation_runs)
  while (( count <= floor && SECONDS < deadline )); do
    sleep 1; journalctl --flush 2>/dev/null || true; count=$(activation_runs)
  done
  echo "$count"
}
runs_before=$(activation_runs)

# Run the real root worker once. No ready candidate means an intentional, mutation-free exit.
systemctl start "$ACTIVATION_SERVICE"
[[ $(systemctl show "$ACTIVATION_SERVICE" --property=Result --value) == 'success' ]] || fail 'manual activation failed'
[[ $(systemctl show "$ACTIVATION_SERVICE" --property=User --value) == 'root' ]] || fail 'activation did not retain root identity'
systemctl is-active --quiet "$ACTIVATION_SERVICE" && fail 'oneshot activation remained active'
manual_runs=$(wait_runs_above "$runs_before" 10)
(( manual_runs > runs_before )) || fail 'manual activation left no journal record'

# Start, but never enable, the real timer and observe a distinct worker invocation.
systemctl start "$ACTIVATION_TIMER"
systemctl is-active --quiet "$ACTIVATION_TIMER" || fail 'activation timer did not become active'
timer_runs=$(wait_runs_above "$manual_runs" 30)
(( timer_runs > manual_runs )) || fail 'timer did not invoke activation'
[[ $(systemctl show "$ACTIVATION_SERVICE" --property=Result --value) == 'success' ]] || fail 'timer activation failed'

# The empty fixture stays empty: no candidate, handoff, lock, status, transaction, socket, or QR worker.
[[ -z $(find "$SESSION" -mindepth 1 -print -quit) ]] || fail 'fake session was mutated'
[[ -z $(find "$SESSION_PARENT" -mindepth 1 -maxdepth 1 ! -name session -print -quit) ]] || fail 'activation created session siblings'
for path in \
  "$ACTIVATION_STATE/status.json" \
  "$ACTIVATION_STATE/transaction.json" \
  "$ACTIVATION_STATE/recovery.json" \
  /run/doers-whatsapp-pairing/broker.sock \
  /run/doers-whatsapp-pairing-arm.json; do
  [[ ! -e $path && ! -L $path ]] || fail "unexpected onboarding artifact $path"
done
[[ $(unit_load_state "$PAIRING_SERVICE") == 'not-found' ]] || fail 'pairing service became loadable'

systemctl stop "$ACTIVATION_TIMER"
systemctl is-active --quiet "$ACTIVATION_TIMER" && fail 'activation timer did not stop'
sleep 1; journalctl --flush 2>/dev/null || true
stopped_runs=$(activation_runs)
sleep 7; journalctl --flush 2>/dev/null || true
[[ $(activation_runs) == "$stopped_runs" ]] || fail 'activation ran after its timer stopped'

printf 'systemd onboarding smoke: root worker and timer passed with an empty session and zero QR\n'
