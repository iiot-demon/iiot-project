#!/usr/bin/env bash
# Interactive Debian console. Each host's Ansible playbooks own its configuration.
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$root"
mode=insecure
host=192.168.10.1
user=yhwach
remote_repo=iiot-lab-gateway
pki="${IIOT_PKI_HOME:-$HOME/.local/share/iiot-pki}"
usage() {
  cat <<'HELP'
Usage: bash up.sh [prepare|insecure|secure|verify|rollback|update-pi] [--gateway-host HOST] [--gateway-user USER] [--gateway-repo PATH]
update-pi Skip an up-to-date Pi, otherwise send the pinned revision to a clean checkout.
prepare   Check/start installed prerequisites on Debian and Pi.
insecure  Default. Start Scenario 1 including phone AP and live telemetry.
secure    Check PKI, stop prior lab workloads, apply both secure networks and start Scenario 2.
verify    Verify deployed secure networks, containers and fresh telemetry.
rollback  Stop secure apps and remove the two managed Scenario 2 network policies.
Always use the normal Debian Docker user. For Pi Ethernet changes use its Wi-Fi IP.
HELP
}
fail() { printf '[FAIL] %s\n' "$*" >&2; exit 1; }
case ${1:-} in prepare|insecure|secure|verify|rollback|update-pi) mode=$1; shift ;; esac
while (( $# )); do
  case $1 in
    --gateway-host) host=${2:?Missing host}; shift 2 ;;
    --gateway-user) user=${2:?Missing user}; shift 2 ;;
    --gateway-repo) remote_repo=${2:?Missing repo}; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
[[ $EUID -ne 0 && -t 0 ]] || fail 'Use an interactive terminal as the Debian Docker user.'
[[ $host =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ && $user =~ ^[a-zA-Z_][a-zA-Z0-9_-]*$ ]] || fail 'Invalid SSH target'
[[ $remote_repo =~ ^[a-zA-Z0-9_./-]+$ && $remote_repo != -* ]] || fail 'Invalid checkout path'
for cmd in git ansible-playbook ssh docker; do command -v "$cmd" >/dev/null || fail "Missing $cmd"; done
unset COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_PROFILES COMPOSE_ENV_FILES
export COMPOSE_DISABLE_ENV_FILE=1
if [[ -n ${DOCKER_CONTEXT:-} ]]; then unset DOCKER_HOST; fi
stage=checkout
trap 'rc=$?; echo "[FAIL] $mode stopped at $stage (exit $rc). Earlier changes remain. Fix this stage and retry." >&2; exit "$rc"' ERR
pin=$(git rev-parse HEAD:iiot-lab-gateway)
[[ $pin =~ ^[0-9a-f]{40}$ ]] || fail 'Missing gateway pin'
# Explicit, offline-capable update. Only the pinned gateway Git history is sent.
# A detached checkout leaves all Pi branches where the operator left them.
if [[ $mode == update-pi ]]; then
  stage=update-pi
  pi_ssh=(ssh -T -o ConnectTimeout=10 -o StrictHostKeyChecking=yes "$user@$host")
  check=$(cat <<'REMOTE'
set -eu
if git cat-file -e "$expected^{commit}" 2>/dev/null && git merge-base --is-ancestor "$expected" HEAD; then
  echo current
  exit 0
fi
edits=$(git status --porcelain --untracked-files=no)
if [ -n "$edits" ]; then
  echo "Pi has tracked edits. Review git status before updating." >&2
  exit 1
fi
echo transfer
REMOTE
)
  remote="cd -- '$remote_repo' && expected='$pin' || exit 1"
  # Probe before creating a bundle. An early SSH exit would break the Git pipe.
  state=$("${pi_ssh[@]}" "$remote
$check" </dev/null)
  case "$state" in
    current) echo '[OK] Pi already contains the pinned revision. Nothing changed.'; exit 0 ;;
    transfer) ;;
    *) fail 'Unexpected response checking the Pi checkout.' ;;
  esac
  [[ $(git -C iiot-lab-gateway rev-parse HEAD) == "$pin" ]] ||
    fail 'Run git submodule update --init iiot-lab-gateway on Debian first.'
  receiver=$(cat <<'REMOTE'
set -eu
bundle=$(mktemp)
trap 'rm -f -- "$bundle"' EXIT
cat > "$bundle"
git fetch --no-tags --no-recurse-submodules "$bundle" HEAD
[ "$(git rev-parse FETCH_HEAD)" = "$expected" ] || exit 1
if git merge-base --is-ancestor "$expected" HEAD; then
  echo 'Pi already contains the pinned revision.'
  exit 0
fi
git merge-base --is-ancestor HEAD "$expected" || {
  echo "Pi history diverged. Review local commits before switching." >&2; exit 1;
}
# Recheck in case the worktree changed during transfer.
edits=$(git status --porcelain --untracked-files=no)
[ -z "$edits" ] || {
  echo "Pi has tracked edits. Review git status before updating." >&2; exit 1;
}
git switch --detach --no-overwrite-ignore "$expected"
REMOTE
)
  git -C iiot-lab-gateway bundle create - HEAD |
    "${pi_ssh[@]}" "$remote
$receiver"
  echo "[OK] Pi checkout includes $pin. No services were changed."
  exit 0
fi
for layer in iiot-lab-infra iiot-lab-cloud iiot-lab-devices; do
  expected=$(git rev-parse "HEAD:$layer")
  [[ -e "$layer/.git" ]] && git -C "$layer" merge-base --is-ancestor "$expected" HEAD ||
    fail "Update $layer with git submodule update --init --recursive"
done
gateway() {
  # Only literal stage names and the locally computed CA digest cross the shell boundary.
  local arg
  for arg in "$@"; do [[ $arg =~ ^[a-z0-9-]+$ ]] || fail 'Invalid gateway argument'; done
  ssh -tt -o ConnectTimeout=10 -o StrictHostKeyChecking=yes "$user@$host" \
    "cd -- '$remote_repo' && { git merge-base --is-ancestor '$pin' HEAD || { echo 'Update the standalone Pi gateway checkout to the pinned revision $pin.' >&2; exit 1; }; } && bash stack.sh $*"
}
network() (
  cd iiot-lab-infra
  ansible-playbook -i debian-host/host.ini -i ovs-host/inventory.ini "$@"
)
insecure_play() (
  cd "$1/insecure"
  shift
  ANSIBLE_CONFIG="$PWD/ansible.cfg" ansible-playbook "$@"
)
cloud() { IIOT_PKI_DIR="$pki/cloud" bash iiot-lab-cloud/secure/lifecycle.sh "$@"; }
infra() { IIOT_PKI_DIR="$pki/infra" IIOT_DEVICES_REPO="$root/iiot-lab-devices" bash iiot-lab-infra/secure/lifecycle.sh "$@"; }
validate_inputs() {
  [[ -f iiot-lab-devices/simulation/modbus_tls.py ]] || fail 'Missing the PKI devices checkout.'
  IIOT_PKI_DIR="$pki/cloud" python3 iiot-lab-cloud/secure/check-pki.py \
    cloud-broker cloud-health cloud-analytics cloud-nodered cloud-web
  IIOT_PKI_DIR="$pki/infra" python3 iiot-lab-infra/secure/check-pki.py \
    temperature-modbus level-modbus heater-modbus valve-modbus temperature-http level-http heater-http valve-http \
    camera-http environment-http energy-http camera-mqtt environment-mqtt energy-mqtt process-controller plant-http management-http simulation-token
  cmp "$pki/infra/temperature-modbus/ca.pem" "$pki/cloud/cloud-broker/ca.pem" || fail 'Mismatched Debian CA bundles.'
  ca=$(sha256sum < "$pki/cloud/cloud-broker/ca.pem")
  ca=${ca%% *}
}
verify_secure() {
  stage=network-verification
  network secure/network/debian-verify.yaml -K
  gateway live
  stage=runtime-verification
  infra verify
  gateway verify
  stage=encrypted-telemetry
  cloud verify
  echo '[OK] Scenario 2 verified, including fresh telemetry for all four field devices.'
}
if [[ $mode == verify ]]; then verify_secure; exit 0; fi
if [[ $mode == secure ]]; then
  stage=certificates
  validate_inputs
fi
stage=debian-prerequisites
network prepare.yaml -K -e "lab_mode=$mode"
stage=pi-prerequisites
if [[ $mode == secure ]]; then
  gateway prepare secure "$ca"
elif [[ $mode == insecure ]]; then
  gateway prepare insecure
else
  gateway prepare
fi
case $mode in
  prepare)
    echo '[OK] Prerequisites ready. Use bash up.sh for Scenario 1 or bash up.sh secure for Scenario 2.'
    exit 0 ;;
  insecure)
    stage=syntax
    insecure_play iiot-lab-infra up.yaml --syntax-check
    insecure_play iiot-lab-cloud up.yaml --syntax-check
    insecure_play iiot-lab-cloud verify-live.yaml --syntax-check
    stage=ot
    insecure_play iiot-lab-infra up.yaml -K
    stage=cloud
    insecure_play iiot-lab-cloud up.yaml -K
    stage=gateway
    gateway insecure
    stage=live-telemetry
    insecure_play iiot-lab-cloud verify-live.yaml
    echo '[OK] Scenario 1 telemetry verified. Dashboard http://127.0.0.1:1880/iiot'
    exit 0 ;;
  rollback)
    stage=secure-rollback
    gateway rollback
    infra down
    cloud down
    if [[ -e /etc/iiot-s2.nft ]]; then
      network secure/network/down.yaml -K -e confirm_remove_policy=true
    fi
    echo '[OK] Secure workloads and network policy removed. Run bash up.sh to start Scenario 1.'
    exit 0 ;;
esac
stage=transition-checks
network secure/network/debian-check.yaml
network secure/network/debian-up.yaml --syntax-check
ot_ids=$(docker ps -aq --filter label=com.docker.compose.project=iiot-ot-simulation)
secure_ids=$(docker ps -aq --filter label=com.docker.compose.project=iiot-ot-simulation --filter label=iiot.pki-generation)
[[ -z $secure_ids || $secure_ids == "$ot_ids" ]] || fail 'Mixed OT profiles detected. Inspect the OT Compose project.'
s1_cloud=$(docker ps -aq --filter label=com.docker.compose.project=iiot-cloud-s1)
if [[ -n $s1_cloud ]]; then
  ansible-playbook -i iiot-lab-cloud/cloud/host.ini iiot-lab-cloud/cloud/playbooks/down.yaml --syntax-check
fi
stage=pi-network
gateway network
stage=detach-ot
if [[ -n $secure_ids ]]; then
  infra down
else
  # The OT play checks ownership and also handles stale ports after a reboot.
  ansible-playbook -i iiot-lab-infra/ot/host.ini iiot-lab-infra/ot/playbooks/down.yaml -K
fi
stage=stop-insecure-cloud
if [[ -n $s1_cloud ]]; then
  ansible-playbook -i iiot-lab-cloud/cloud/host.ini iiot-lab-cloud/cloud/playbooks/down.yaml
fi
stage=debian-network
network secure/network/debian-up.yaml -K
stage=secure-preflight
cloud preflight
infra preflight
gateway preflight
stage=secure-cloud
cloud up
stage=secure-ot
infra up
stage=secure-gateway
gateway up
verify_secure
