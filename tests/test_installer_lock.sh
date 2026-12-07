#!/usr/bin/env bash
# Test flock diagnostics without launching or terminating a real installer.
set -euo pipefail
source <(sed -n '/^installer_lock_diagnostics() {/,/^}/p' install.sh)
say() { printf '%s\n' "$*"; }
warn() { printf '[WARN] %s\n' "$*"; }
work="$(mktemp -d)"
holder=''
trap 'if [[ -n "$holder" ]]; then kill "$holder" 2>/dev/null || :; wait "$holder" 2>/dev/null || :; fi; rm -rf "$work"' EXIT
lock="$work/installer.lock"
# An installer-named process holds fd 9 and its flock.
bash -c 'exec 9>"$1"; flock -n 9; exec -a "bash /opt/vps-installer/install.sh" sleep 30' _ "$lock" &
holder="$!"
sleep 0.3
if flock -n "$lock" -c ':'; then
  echo 'Fixture failed to acquire lock' >&2
  exit 1
fi
output="$(installer_lock_diagnostics "$lock")"
grep -Fq "Lock holder PID $holder:" <<< "$output"
grep -Fq "sudo kill -TERM $holder" <<< "$output"
kill "$holder"
wait "$holder" 2>/dev/null || :
holder=''
# Unlocked file must not produce an unsafe, guessed PID.
output="$(installer_lock_diagnostics "$lock")"
grep -Fq 'Cannot identify the lock holder' <<< "$output"
! grep -Fq 'sudo kill -TERM' <<< "$output"
echo 'Installer lock diagnostics passed'
