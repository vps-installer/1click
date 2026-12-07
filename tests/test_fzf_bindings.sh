#!/usr/bin/env bash
# Regression tests use temporary paths and never modify host dpkg settings.
set -euo pipefail
source lib/system.sh
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
binding="$work/doc/fzf/examples/key-bindings.bash"
cfg="$work/dpkg"
mkdir -p "$cfg"
requests=0
run_step() {
  requests=$((requests+1))
  if [[ "${restore_bindings:-no}" == yes ]]; then
    mkdir -p "$(dirname "$binding")"
    printf '# fzf fixture\n' > "$binding"
  fi
}
die() { printf '%s\n' "$*" >&2; return 1; }
# Existing binding: no reinstall or new dpkg rule.
mkdir -p "$(dirname "$binding")"
printf '# existing\n' > "$binding"
ensure_fzf_bindings "$binding" "$cfg"
[[ "$requests" -eq 0 && ! -e "$cfg/zz-vps-installer-fzf" ]]
# Minimal Ubuntu: add a later include, then restore.
rm "$binding"
printf '%s\n' 'path-exclude=/usr/share/doc/*' > "$cfg/excludes"
restore_bindings=yes
ensure_fzf_bindings "$binding" "$cfg"
[[ "$requests" -eq 1 && -r "$binding" ]]
grep -Fxq 'path-include=/usr/share/doc/fzf/examples/key-bindings.bash' "$cfg/zz-vps-installer-fzf"
# Ordinary Ubuntu: reinstall missing binding without an extra rule.
rm -f "$binding" "$cfg/excludes" "$cfg/zz-vps-installer-fzf"
ensure_fzf_bindings "$binding" "$cfg"
[[ "$requests" -eq 2 && ! -e "$cfg/zz-vps-installer-fzf" ]]
# A failed restore must be rejected.
rm -f "$binding"
restore_bindings=no
if ensure_fzf_bindings "$binding" "$cfg" 2>/dev/null; then
  echo 'Missing bindings incorrectly accepted' >&2
  exit 1
fi
echo 'fzf binding regression checks passed'
