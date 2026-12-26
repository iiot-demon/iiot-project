#!/usr/bin/env bash
# Thin orchestration: workload repositories own startup and configuration.
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
host=192.168.10.1; user=yhwach; remote_repo=iiot-lab-gateway
local_pki="${IIOT_PKI_HOME:-$HOME/.local/share/iiot-pki}"
while (( $# )); do
    case "$1" in
      --gateway-host) host="${2:?}"; shift 2 ;;
      --gateway-user) user="${2:?}"; shift 2 ;;
      --gateway-repo) remote_repo="${2:?}"; shift 2 ;;
      *) echo "Usage: bash secure/up.sh [--gateway-host HOST] [--gateway-user USER] [--gateway-repo PATH]"; exit 2 ;;
    esac
done
[[ $EUID -ne 0 && -t 0 ]] || { echo "Run interactively as the Debian Docker user." >&2; exit 1; }
[[ $host =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ && $user =~ ^[a-zA-Z_][a-zA-Z0-9_-]*$ && $remote_repo =~ ^[a-zA-Z0-9_./-]+$ && $remote_repo != -* ]] || { echo "Invalid SSH input" >&2; exit 2; }
for repo in iiot-lab-infra iiot-lab-cloud iiot-lab-gateway; do
    [[ -f "$root/$repo/secure/lifecycle.sh" ]] || { echo "Update the PKI submodule: $repo"; exit 1; }
done
[[ -f "$root/iiot-lab-devices/simulation/modbus_tls.py" ]] || { echo "Update PKI devices submodule"; exit 1; }
gateway_expected="$(git -C "$root" rev-parse HEAD:iiot-lab-gateway)"
[[ $gateway_expected =~ ^[0-9a-f]{40}$ ]]
cloud() { IIOT_PKI_DIR="$local_pki/cloud" bash "$root/iiot-lab-cloud/secure/lifecycle.sh" "$@"; }
infra() { sudo env IIOT_PKI_DIR="$local_pki/infra" IIOT_DEVICES_REPO="$root/iiot-lab-devices" bash "$root/iiot-lab-infra/secure/lifecycle.sh" "$@"; }
gateway() {
    ssh -tt -o ConnectTimeout=10 -o StrictHostKeyChecking=yes "$user@$host"         "cd -- '$remote_repo' && git merge-base --is-ancestor '$gateway_expected' HEAD && sudo env IIOT_PKI_DIR=\"\$HOME/.local/share/iiot-pki/gateway\" bash secure/lifecycle.sh '$1'"
}
# Root certificate agreement across Debian's two independently provisioned bundles.
cmp "$local_pki/infra/temperature-modbus/ca.pem" "$local_pki/cloud/cloud-broker/ca.pem"
cloud preflight
infra preflight
gateway preflight
cloud up
infra up
gateway up
cloud verify
infra verify
gateway verify
printf '[OK] PKI application layers started. Verify live telemetry and dashboard with the operator certificate.\n'
