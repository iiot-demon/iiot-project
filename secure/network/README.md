# Scenario 2 • 802.1Q network runbook

Apply locally on the Debian VM (simulation and cloud) and on the Pi.
VXLAN is the simulated wire only. The dedicated 192.168.10.2 ↔ .1
Ethernet underlay carries UDP 4789 from the configured peer. Use a
1500-byte IPv4 underlay and 1446-byte inner MTU to accommodate 802.1Q.

| VLAN | Prefix | Placement and role |
|---|---|---|
| 10 | 172.30.88.0/24 | Protected access ports for .20, .21, .30, .31. Pi br-sim .1 |
| 20 | 172.30.20.0/24 | Process controller .40, Pi iiot-ctrl20 .1 |
| 30 | 172.30.30.0/24 | Camera .50, environment .51, energy .52, Pi iiot-iot30 .1 |
| 40 | 172.30.40.0/24 | Pi Docker bridge br-iiot-s2, local DMZ. Broker .10, collector .11, forwarder .12 |
| 50 | 172.30.89.0/24 | Debian Docker bridge br-iiot-mgmt, local simulation management. Console .10 and plant .40 |
| 60 | 172.30.99.0/24 | Cloud broker .2, Pi .1 on br-cloud |

The OT tunnel (vxlan0, VNI 100) trunks only 10,20,30. Debian br-sim
LOCAL is parked on unused VLAN 4094. The cloud wire (vxlan1, VNI 200)
trunks only 60. Both local Docker bridges use Linux bridge VLAN filtering
and an untagged default PVID, 40 or 50. Neither extends onto the trunks.
There is no separate DMZ VM. The DMZ shares the Pi kernel.

### Allowed traffic

- Controller → four field devices TCP 5020 through the Pi, with a specific
  return route on the devices. Devices have no default OT route. Debian uses
  protected OVS ports and OpenFlow matching each reserved ofport, MAC, IP and
  TCP direction. ARP is allowed for each configured source.
- IoT publishers → 172.30.88.1:1883, DNAT to the DMZ broker. Existing PKI
  server names and addresses remain valid. Within the DMZ only collector
  and forwarder may initiate MQTT to the broker. Only the collector can
  poll field devices and only the forwarder can initiate cloud MQTT from
  that bridge. The Pi itself can probe those same services.
- Forwarder → cloud .2:1884 via Pi masquerading. No direct OT ↔ cloud routing.
- Management peers use the existing HTTPS simulation APIs on TCP 8000.
  Only the console, plant and specific physical-model dependencies are
  allowed to initiate those requests. Management and Node-RED UIs stay
  bound to loopback (8080 and 1880). Existing Wazuh uplink is unchanged.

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
Before updating a running PKI profile, stop the applications with their old
secure/lifecycle.sh down commands and existing bundle paths. Retain volumes.
Use Docker Compose 2.24.4+ with !override support. Debian uses the current
local Docker context for both OT and cloud, including rootless Docker. Run
Ansible as its owning user, never with sudo on the whole playbook. Only the
host OVS and firewall tasks escalate. The Pi still requires rootful Docker
with the iptables backend, DOCKER-USER and IPv4 forwarding. On Debian,
rootless management VLAN 50 and its filtering are applied inside the
RootlessKit child network namespace; the host VLAN/OVS policy remains in place.
Use the same Docker context for network setup, apps, verification and teardown.
Reserve the table names inet iiot_s2 and bridge iiot_s2_l2, OpenFlow cookie
0x5102 and ports 1020/1021/1030/1031/1040/1050/1051/1052. Keep the two OVS
bridges standalone and free of foreign flows. Reserve the prefixes above.
If Pi hardening was applied before this VLAN change, roll it back with its
down and reset playbooks, then apply the updated hardening profile and test
a second SSH session before confirming. Its old DNAT rules block VLAN 30.

Use the same parent revision on both hosts. From the project root on Debian
run git submodule update --init --recursive. On the Pi only the gateway
submodule is needed. The commands below assume a fresh checkout named
~/iiot-project on each host. Do not reset a working tree with local changes.

### Debian VM

Check the existing daemon first with `docker context show` and `docker info`.
For a standard rootless installation, start the existing service with
`systemctl --user start docker` if needed. No second daemon is required.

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

This removes the VLAN policy, gateway VLAN interfaces, empty Docker network,
OpenFlow rules and routing exceptions. It restores shared OVS ports to their
untagged baseline. Reapply the original OVS up plays to restore MTU 1450
before Scenario 1. It keeps shared Ethernet,
OVS, cloud guard, IDS mirrors, volumes and Pi hardening. For a full lab
teardown follow the individual ovs-host and host down playbooks only after
detaching workloads and mirrors. There is no automatic distributed rollback.
If deployment stops, check the last task and verify both sides before startup.

## Boundaries

Keep the physical link isolated. VXLAN alone provides no encryption or
peer authentication. Use the secure PKI applications. IP filters cannot
authenticate individual containers. After reboot or any OT container recreation rerun the secure
application launcher to attach the transient veth pairs. Verify again after
restarting OVS or Docker. On rootless Debian, a daemon restart may replace
its network namespace. Secure OT containers use manual restart policy so
they do not auto-start with missing OVS attachments. With the daemon running,
run `sudo systemctl restart iiot-s2-links.service` and then rerun the secure
launcher to restore the attachments and policy. No hardware VLAN support is required for simulated
links. The Pi sees routed traffic, not every local management exchange.
Keep SSH policies, Wi-Fi, host isolation and certificate renewal under
separate management. The physical hosts and their Docker administrators
remain trusted. A compromised host can change its switch policy.
