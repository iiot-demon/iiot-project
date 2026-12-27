#!/bin/bash
# GitHub disposable lab only. Exercise the same attachment helper used by secure/up.sh.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true ]]
sudo ovs-vsctl set Interface vxlan0 type=vxlan options:remote_ip=192.0.2.23 options:key=100
names=(temperature level heater valve process-controller camera environment energy)
for n in "${names[@]}"; do
  docker run -d --name "fixture-$n" --network none \
    --label com.docker.compose.project=iiot-ot-simulation \
    --label "com.docker.compose.service=$n" -e OT_LINK_MODE=vxlan -e IIOT_TLS_REQUIRED=1 alpine:3.22 sleep 180
done
helper=(sudo env IIOT_S2_VLAN=1 OT_MTU=1446 python3 ../../iiot-lab-infra/ot/endpoints.py)
"${helper[@]}" preflight
"${helper[@]}" attach
"${helper[@]}" verify
for n in "${names[@]}"; do docker rm -f "fixture-$n"; done
"${helper[@]}" detach
