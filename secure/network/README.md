# Scenario 2 network runbook

Two host-local Ansible entry points in the parent reuse the pinned host and OVS
playbooks and inventories. Debian runs the virtual OT devices and cloud.
The Pi is the application gateway. No extra VM, phone AP or routed DMZ.
The Pi terminates MQTT and originates a separate authenticated connection
to the cloud. The Wazuh manager is external and unchanged.

| Path | Allowed lab traffic |
|---|---|
| Pi eth0 192.168.10.1/24 ↔ Debian enp0s8 192.168.10.2/24 | VXLAN UDP 4789 only from the configured peer. SSH remains subject to host policy |
| br-sim VNI 100 MTU 1450 | .50/.51/.52 → 172.30.88.1:1883, Pi and br-iiot-s2 → 172.30.88.20/.21/.30/.31:5020 |
| br-cloud VNI 200 MTU 1450 | Pi and br-iiot-s2 → 172.30.99.2:1884. The Pi masquerades container traffic as 172.30.99.1 |
| Debian management | Compose management 172.30.89.0/24, block new routed access across its boundary. HTTPS on loopback 8080 and 1880 |

## Before applying

Use a maintenance window. Back up host network config. Finish the Pi package
repair (dpkg --audit must be empty). Install NetworkManager, iproute2,
openvswitch-switch, nftables and Ansible with community.general on Debian,
and the same host tools plus ansible-core on the Pi. The Debian play reactivates the named profile. Confirm the dedicated
Ethernet adapters and connection names with nmcli device status. Do not use
interfaces or bridge names shared with other workloads. Reserve both OVS
bridges, tunnel names and host UDP 4789 exclusively for this lab. Use the
Debian local console and Pi console or Wi-Fi SSH. Do not run over the link
being configured. Stop Scenario 1 workloads including any phone receiver.
If upgrading a running secure gateway, use its secure/lifecycle.sh down
with its existing PKI bundle first so Compose recreates the default network
as br-iiot-s2. Keep volumes. Check no unrelated interface owns that name.

Use the same parent revision on both hosts. From the project root on Debian
run git submodule update --init --recursive. On the Pi only the gateway
submodule is needed. The commands below assume a fresh checkout named
~/iiot-project on each host. Do not reset a working tree with local changes.

### Debian VM

    cd ~/iiot-project/secure/network
    infra=../../iiot-lab-infra
    deb=(-i "$infra/debian-host/host.ini" -i "$infra/ovs-host/inventory.ini")
    ansible-playbook "${deb[@]}" debian-up.yaml -K
    ansible-playbook "${deb[@]}" debian-verify.yaml -K

### Pi

    cd ~/iiot-project
    git submodule update --init iiot-lab-gateway
    cd secure/network
    gw=../../iiot-lab-gateway
    pi=(-i "$gw/raspberry-host/host.ini" -i "$gw/ovs-host/host.ini")
    ansible-playbook "${pi[@]}" pi-up.yaml -K
    ansible-playbook "${pi[@]}" pi-verify.yaml -K

For a different Ethernet NIC pass -e ifname=NAME to every command on
that side, plus -e underlay_ifname=NAME on the Pi. Match the Pi hardening
VXLAN and SSH allowlists. The shared underlay plays may reactivate a profile.
The local verify plays check configuration, persistent units and active rules.
They do not require the other host to be online.

### Applications and acceptance

Provision the [PKI](../../pki/README.md) using the existing workflow.
On Debian from the project root, target the same Pi checkout:

    bash secure/up.sh --gateway-repo iiot-project/iiot-lab-gateway

On the Pi in the shell with the pi array defined above:

    ansible-playbook "${pi[@]}" live.yaml -K
    sudo nft list table inet iiot_s2

The probes test TCP from the host only. Check actual device updates and
gateway heartbeat in the authenticated dashboard, controller traffic, fresh
Suricata mirror counters and Wazuh connectivity separately. Recheck after
reboot and after firewall reloads. A global ruleset flush removes the policy.
Host firewall rules may restrict these paths further. Existing tracked sessions
may survive changes. The systemd unit orders startup but cannot guarantee
fail-closed behavior if nft fails at boot.

### Rollback on each host

Stop secure workloads first. From secure/network use the matching inventory:

    ansible-playbook "${pi[@]}" down.yaml -K -e confirm_remove_policy=true
    # On Debian instead
    ansible-playbook "${deb[@]}" down.yaml -K -e confirm_remove_policy=true

This removes just the additional policy and its unit. It keeps shared Ethernet,
OVS, cloud guard, IDS mirrors, volumes and Pi hardening. For a full lab
teardown follow the individual ovs-host and host down playbooks only after
detaching workloads and mirrors. There is no automatic distributed rollback.
If deployment stops, check the last task and verify both sides before startup.

## Boundaries

Keep the physical link isolated. VXLAN alone provides no encryption or
peer authentication. Use the secure PKI applications. IP filters cannot
authenticate individual containers. The host policy does not inspect
OVS-switched device-to-device frames, traffic within a Docker bridge, or
other host services on management interfaces. The process controller still
talks directly to its devices. This is host and routed segmentation, not
per-device isolation. This runbook leaves Wi-Fi, SSH settings, internet
routes, the external manager and the Scenario 1 launcher unchanged.
