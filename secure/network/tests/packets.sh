#!/bin/bash
# CI only. No rules on the runner's default network namespace.
set -euo pipefail
for side in pi debian; do
  ns=iiot-test-$side-$$
  peer=$ns-peer
  ip netns add "$ns"
  ip netns add "$peer"
  trap 'ip netns del "$ns"; ip netns del "$peer"' EXIT
  if [[ $side == pi ]]; then
    dev=iiot-iot30; localip=172.30.30.1; allowed=172.30.30.50; denied=172.30.30.20; port=1883
  else
    dev=br-cloud; localip=172.30.99.2; allowed=172.30.99.1; denied=172.30.99.3; port=1884
  fi
  ip -n "$ns" link add "$dev" type veth peer name client netns "$peer"
  ip -n "$ns" addr add "$localip/24" dev "$dev"
  ip -n "$ns" link set "$dev" up
  ip -n "$peer" addr add "$allowed/24" dev client
  ip -n "$peer" addr add "$denied/24" dev client
  ip -n "$peer" link set client up
  if [[ $side == pi ]]; then
    ip -n "$ns" addr add 172.30.88.1/32 dev "$dev"
    ip -n "$peer" route add 172.30.88.1 via "$localip"
    localip=172.30.88.1
  fi
  ip netns exec "$ns" nft -f "/tmp/$side.nft"
  ip netns exec "$ns" python3 -c 'import socket,sys,time
sockets=[]
for port in [int(sys.argv[1]),8080]:
    s=socket.socket()
    s.bind(("",port))
    s.listen()
    sockets.append(s)
time.sleep(10)' "$port" &
  listener=$!
  sleep 0.5
  ip netns exec "$peer" python3 - "$localip" "$allowed" "$denied" "$port" <<'PY'
import socket,sys
dest,allowed,denied,port=sys.argv[1:]
for src,p,ok in [(allowed,int(port),True),(denied,int(port),False),(allowed,8080,False)]:
    with socket.socket() as sock:
        sock.bind((src,0))
        sock.settimeout(1)
        try:
            sock.connect((dest,p))
        except TimeoutError:
            assert not ok
        else:
            assert ok
        print(src,dest,p,"allow" if ok else "drop")
PY
  kill "$listener"
  ip netns del "$ns"
  ip netns del "$peer"
  trap - EXIT
done
