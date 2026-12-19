#!/usr/bin/env bash
# Interactive orchestration only. The Ansible layers own all configuration.
set -Eeuo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
gateway_host=192.168.10.1
gateway_user=yhwach
gateway_repo=iiot-lab-gateway

usage() {
  cat <<'HELP'
Usage: ./up.sh [--gateway-host HOST] [--gateway-user USER] [--gateway-repo PATH]
Run as the normal Debian Docker user from an interactive terminal.
Defaults: yhwach@192.168.10.1, checkout ~/iiot-lab-gateway.
For initial Ethernet configuration on the Pi, use its Wi-Fi management IP.
HELP
}
die() { printf '[FAIL] %s\n' "$*" >&2; exit 1; }
while (( $# )); do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --gateway-host|--gateway-user|--gateway-repo)
      (( $# >= 2 )) || die "Missing value for $1"
      case "$1" in
        --gateway-host) gateway_host="$2" ;;
        --gateway-user) gateway_user="$2" ;;
        --gateway-repo) gateway_repo="$2" ;;
      esac
      shift 2 ;;
    *) usage >&2; die "Unknown option: $1" ;;
  esac
done
(( EUID != 0 )) || die "Run as your normal Debian Docker user, not sudo/root."
[[ -t 0 ]] || die "An interactive terminal is required for separate Debian/Pi sudo and Wi-Fi passwords."
[[ "$gateway_host" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]] || die "Invalid gateway host"
[[ "$gateway_user" =~ ^[A-Za-z_][A-Za-z0-9_-]*$ ]] || die "Invalid gateway user"
[[ "$gateway_repo" =~ ^[A-Za-z0-9_./-]+$ && "$gateway_repo" != -* ]] || die "Invalid gateway checkout path"

for cmd in git ansible-playbook ssh; do
  command -v "$cmd" >/dev/null || die "Install $cmd first."
done

for layer in iiot-lab-infra iiot-lab-cloud; do
  [[ -f "$root/$layer/insecure/up.yaml" && -f "$root/$layer/insecure/ansible.cfg" ]] ||
    die "$layer is missing its insecure entry point. Run git submodule update --init --recursive after reviewing local changes."
  expected="$(git -C "$root" rev-parse "HEAD:$layer")"
  git -C "$root/$layer" merge-base --is-ancestor "$expected" HEAD ||
    die "$layer checkout does not include the project-pinned revision $expected. Update the submodule without discarding local changes."
done
[[ -f "$root/iiot-lab-cloud/insecure/verify-live.yaml" ]] || die "Cloud live verification playbook is missing."
gateway_expected="$(git -C "$root" rev-parse HEAD:iiot-lab-gateway)"
[[ "$gateway_expected" =~ ^[0-9a-f]{40}$ ]] || die "Invalid pinned gateway revision"

stage=preflight
trap 'rc=$?; printf "[FAIL] Stage %s stopped (exit %s). Earlier stages remain running; no automatic network rollback.\n" "$stage" "$rc" >&2; exit "$rc"' ERR

run_local() (
  cd -- "$root/$1/insecure"
  shift
  ANSIBLE_CONFIG="$PWD/ansible.cfg" ansible-playbook "$@"
)
printf '[1/5] Validate local Ansible entry points\n'
run_local iiot-lab-infra up.yaml --syntax-check
run_local iiot-lab-cloud up.yaml --syntax-check
run_local iiot-lab-cloud verify-live.yaml --syntax-check

stage=infra
printf '[2/5] Debian Ethernet, OVS overlays, OT simulation\n'
run_local iiot-lab-infra up.yaml -K

stage=cloud
printf '[3/5] Debian cloud broker, Node-RED and analytics\n'
run_local iiot-lab-cloud up.yaml -K

stage=gateway
printf '[4/5] Raspberry Pi gateway via SSH (%s@%s)\n' "$gateway_user" "$gateway_host"
# A PTY keeps the remote Ansible -K and private Wi-Fi password prompt interactive.
# Never modify the remote checkout or disable SSH host-key verification.
remote="cd -- '$gateway_repo' && { git merge-base --is-ancestor '$gateway_expected' HEAD || { echo 'Pi checkout is older than the project-pinned gateway. Update it first.' >&2; exit 1; }; } && cd insecure && ansible-playbook up.yaml -K"
ssh -tt -o ConnectTimeout=10 -o StrictHostKeyChecking=yes "$gateway_user@$gateway_host" "$remote"

stage=live-verification
printf '[5/5] Verify fresh OT gateway telemetry inside the cloud broker\n'
run_local iiot-lab-cloud verify-live.yaml

printf '[OK] Insecure lab started and fresh gateway telemetry verified.\n'
printf 'Dashboard: http://127.0.0.1:1880/iiot\n'
