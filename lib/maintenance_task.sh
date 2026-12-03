#!/usr/bin/env bash
# Runtime jobs for Ubuntu APT and existing AmneziaWG GeoBlock.
set -Eeuo pipefail
export DEBIAN_FRONTEND=noninteractive
export LC_ALL=C.UTF-8
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
umask 077
NOTIFY=/usr/local/sbin/vps-maintenance-notify
CONFIG=/etc/vps-installer/maintenance.env
[[ $EUID -eq 0 ]] || { echo 'Root required' >&2; exit 1; }
[[ -f "$CONFIG" ]] && source "$CONFIG"
notify() { [[ -x "$NOTIFY" ]] && "$NOTIFY" "$1" "$2" "$3" || :; }
# Runtime checks never modify DKMS, packages, client profiles or firewall rules.
# A leftover awg0.conf or installed binary does not mean AWG is running here.
# An enabled instance is still checked even if it has stopped unexpectedly.
awg_is_installed() {
  [[ -s /etc/amnezia/amneziawg/awg0.conf ]] || return 1
  systemctl is-enabled --quiet awg-quick@awg0.service ||
    systemctl is-active --quiet awg-quick@awg0.service ||
    ip link show dev awg0 >/dev/null 2>&1
}
check_awg_health() {
  awg_is_installed || return 0
  local failures=()
  modinfo -k "$(uname -r)" amneziawg >/dev/null 2>&1 || failures+=(dkms-current-kernel)
  for unit in awg-quick@awg0.service awg-geoblock.service awg-dns.service; do
    systemctl is-active --quiet "$unit" || failures+=("$unit")
  done
  if command -v awg >/dev/null 2>&1; then
    awg show awg0 >/dev/null 2>&1 || failures+=(awg0)
  else
    failures+=(awg-tools)
  fi
  if [[ -x /usr/local/sbin/awg-geoblock-check.sh ]]; then
    /usr/local/sbin/awg-geoblock-check.sh >/dev/null 2>&1 || failures+=(geoblock-policy)
  else
    failures+=(geoblock-checker)
  fi
  if (( ${#failures[@]} )); then
    printf 'AmneziaWG health check failed: %s\n' "${failures[*]}" >&2
    return 1
  fi
}

# Determine the kernel selected by default, not just the highest /boot filename.
# If we cannot determine the next kernel safely, refuse automated reboot.
check_awg_reboot_ready() {
  awg_is_installed || return 0
  local next_kernel
  next_kernel="$(find /boot -maxdepth 1 -name 'vmlinuz-*' -printf '%f\n' | sed 's/^vmlinuz-//' | sort -V | tail -n 1)"
  [[ -n "$next_kernel" ]] || { echo 'Cannot identify next kernel.' >&2; return 1; }
  modinfo -k "$next_kernel" amneziawg >/dev/null 2>&1 || {
    echo "Missing AmneziaWG module for kernel $next_kernel." >&2
    return 1
  }
  # With custom boot loaders the highest-version kernel may not be the default.
  # This is intentionally conservative: do not automatically reboot if uncertain.
  if command -v grub-editenv >/dev/null 2>&1; then
    local saved
    saved="$(grub-editenv list 2>/dev/null | sed -n 's/^saved_entry=//p')"
    if [[ -n "$saved" ]]; then
      echo 'GRUB saved_entry overrides default; manual reboot verification required.' >&2
      return 1
    fi
  fi
}

mode="${1:-}"
case "$mode" in
  apt)
    exec 9>/run/lock/vps-maintenance-apt.lock
    flock -n 9 || { echo 'Maintenance APT already running' >&2; exit 1; }
    current="$(mktemp /var/log/vps-maintenance-apt.XXXXXXXX)"
    trap 'rm -f -- "$current"' EXIT
    # Keep historical execution output in journal; bound this email report to 18 KB.
    echo "Starting APT: $(date -Is)" | tee "$current"
    result=0
    apt-get --error-on=any -o DPkg::Lock::Timeout=180 -o Acquire::Retries=2 update 2>&1 | tee -a "$current" || result=1
    if (( result == 0 )); then
      apt-get -y --with-new-pkgs \
        -o DPkg::Lock::Timeout=180 -o Acquire::Retries=2 \
        -o Dpkg::Options::=--force-confdef \
        -o Dpkg::Options::=--force-confold \
        upgrade 2>&1 | tee -a "$current" || result=1
    fi
    if (( result != 0 )); then
      notify apt failed "APT upgrade failed on $(hostname). Check journalctl -u vps-maintenance-apt.service"
      exit 1
    fi
    echo "APT completed: $(date -Is)"
    echo 'APT_STATUS: SUCCESS'
    # Report VPN health separately: a VPN issue must never mislabel successful APT.
    # An unhealthy configured AWG still blocks an automatic reboot (fail closed).
    awg_healthy=yes
    if ! awg_is_installed; then
      echo 'AWG_HEALTH: NOT INSTALLED'
    elif ! check_awg_health; then
      awg_healthy=no
      echo 'AWG_HEALTH: FAILED'
      notify awg failed "APT succeeded; AmneziaWG health check failed on $(hostname). Automatic reboot blocked."
    else
      echo 'AWG_HEALTH: OK'
    fi
    if [[ -f /run/reboot-required ]]; then
      notify apt reboot-required "APT upgrade completed. Reboot required on $(hostname)."
      if [[ ${MAINT_AUTO_REBOOT:-no} == yes ]]; then
        if [[ "$awg_healthy" != yes ]]; then
          echo 'REBOOT_STATUS: BLOCKED (AmneziaWG unhealthy)'
        elif ! check_awg_reboot_ready; then
          echo 'REBOOT_STATUS: BLOCKED (AmneziaWG module not ready for next kernel)'
          notify awg failed "Automatic reboot blocked: cannot verify AmneziaWG module for next kernel."
        else
          install -d -m 700 /var/lib/vps-maintenance
          date -Is > /var/lib/vps-maintenance/reboot-pending
          systemctl reboot
        fi
      fi
    else
      notify apt updated "APT upgrade completed successfully on $(hostname)."
    fi
    ;;
  awg)
    updater=/usr/local/sbin/awg-geoblock-update.py
    [[ -x "$updater" ]] || { echo "Missing updater: $updater" >&2; exit 1; }
    output="$(mktemp)"
    trap 'rm -f -- "$output"' EXIT
    if "$updater" >"$output" 2>&1; then
      cat "$output"
      if grep -q '^UPDATED:' "$output"; then
        notify awg updated "AmneziaWG GeoBlock updated on $(hostname)."
      fi
    else
      cat "$output" >&2
      notify awg failed "AmneziaWG GeoBlock update failed on $(hostname)."
      exit 1
    fi
    ;;
  boot-check)
    flag=/var/lib/vps-maintenance/reboot-pending
    [[ -f "$flag" ]] || exit 0
    # multi-user.target can start this unit in parallel with SSH and VPN.
    # Retry boundedly; fail only if essential services remain unhealthy.
    boot_check_attempts=40
    boot_check_interval=3
    for ((attempt=1; attempt<=boot_check_attempts; attempt++)); do
      issue=()
      for unit in ssh.service fail2ban.service; do
        systemctl is-active --quiet "$unit" || issue+=("$unit")
      done
      if [[ -f /usr/local/etc/xray/config.json ]]; then
        systemctl is-active --quiet xray.service || issue+=(xray.service)
      fi
      if awg_is_installed; then
        for unit in awg-quick@awg0.service awg-geoblock.service awg-dns.service; do
          systemctl is-active --quiet "$unit" || issue+=("$unit")
        done
        # Avoid noisy failures while services are still coming up.
        if (( ${#issue[@]} == 0 )); then
          check_awg_health >/dev/null 2>&1 || issue+=(awg-health)
        fi
      fi
      if (( ${#issue[@]} == 0 )); then
        echo "BOOT_HEALTH: OK (attempt $attempt/$boot_check_attempts)"
        notify boot healthy "VPS reboot health check passed on $(hostname)."
        rm -f "$flag"
        break
      fi
      if (( attempt < boot_check_attempts )); then
        sleep "$boot_check_interval"
      else
        if awg_is_installed; then check_awg_health >&2 || :; fi
        printf 'BOOT_HEALTH: FAILED after %s attempts\n' "$boot_check_attempts" >&2
        echo "Post-boot failures: ${issue[*]}" >&2
        notify boot failed "VPS post-reboot problems on $(hostname): ${issue[*]}"
        exit 1
      fi
    done
    ;;
  *) echo 'Usage: maintenance_task.sh {apt|awg|boot-check}' >&2; exit 2 ;;
esac
