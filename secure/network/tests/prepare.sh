#!/usr/bin/env bash
# CI-only disposable NIC. Fake the saved NM profile lookup, never change the uplink.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true ]]
tmp=$(mktemp -d)
uplink=$(ip -4 route show default | awk 'NR==1 {print $5}')
test -n "$uplink"
sudo ip link add enp0s8 type dummy
trap 'sudo ip link del enp0s8; rm -f "$tmp/nmcli"; rmdir "$tmp"' EXIT
sudo ip addr add 192.168.10.2/24 dev enp0s8
sudo ip link set enp0s8 up
cat > "$tmp/nmcli" <<'STUB'
#!/usr/bin/env bash
case "$*" in
  '-g connection.interface-name connection show id simulation') echo enp0s8 ;;
  '-g connection.interface-name connection show id iiot-ot-base') echo enp0s8 ;;
  '-g GENERAL.CONNECTION device show enp0s8') echo iiot-ot-base ;;
  *) exit 88 ;;
esac
STUB
chmod +x "$tmp/nmcli"
export PATH="$tmp:$PATH"
opts=(-e '{"ansible_become":false}' -e lab_mode=insecure)
(
  cd ../../iiot-lab-infra
  ansible-playbook -i debian-host/host.ini -i ovs-host/inventory.ini prepare.yaml "${opts[@]}"
)
(
  cd ../../iiot-lab-gateway
  ansible-playbook -i raspberry-host/host.ini -i ovs-host/host.ini prepare.yaml "${opts[@]}" \
      -e ifname=enp0s8 -e "uplink_ifname=$uplink"
)
