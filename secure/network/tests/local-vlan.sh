#!/bin/bash
# CI only: test bridge access VLANs and actual filtering on new Docker veths.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true ]]
if [[ $1 == pi ]]; then
    net=iiot-s2-dmz; vlan=40; client=172.30.40.11; server=172.30.40.10; port=1883
else
    net=iiot-s2-management; vlan=50; client=172.30.89.40; server=172.30.89.20; port=8000
fi
trap 'docker rm -f s2-test-a s2-test-b' EXIT
docker run -d --name s2-test-a --ip "$client" --network "$net" alpine:3.22 sleep 90
docker run -d --name s2-test-b --ip "$server" --network "$net" alpine:3.22 sleep 90
for n in s2-test-a s2-test-b; do
    id=$(docker exec "$n" cat /sys/class/net/eth0/iflink)
    link=$(ip -o link | awk -v id="$id:" '$1 == id {split($2,a,"@");print a[1]}')
    bridge vlan show dev "$link" | grep -E "[[:space:]]$vlan[[:space:]]+PVID Egress Untagged"
done
sudo nsenter -t "$(docker inspect -f '{{.State.Pid}}' s2-test-b)" -n python3 - "$port" <<'PY' &
import socket,sys,time
servers=[]
for p in (int(sys.argv[1]),9999):
    s=socket.socket()
    s.bind(('',p))
    s.listen()
    servers.append(s)
time.sleep(6)
PY
sleep 1
sudo nsenter -t "$(docker inspect -f '{{.State.Pid}}' s2-test-a)" -n python3 - "$server" "$port" <<'PY'
import socket,sys
socket.create_connection((sys.argv[1],int(sys.argv[2])),timeout=2).close()
try:
    socket.create_connection((sys.argv[1],9999), timeout=1)
except TimeoutError:
    print('Local VLAN allowed expected traffic and dropped port 9999')
else:
    raise AssertionError('Unexpected local bridge access')
PY
wait
