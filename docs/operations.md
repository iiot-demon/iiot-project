# Install and operate the lab

[Project home](../README.md) · [Architecture](architecture.md) · [PKI](../pki/README.md) · [Monitoring](monitoring.md)

All `up.sh` commands run **from the interactive Debian VM console as the user who owns the Docker context**. Debian preparation checks that it is running locally. Leave privilege escalation to the individual Ansible tasks. The Pi runs its own playbooks over SSH using its standalone checkout.

## First-time setup

### 1. Prepare both hosts

Use a dedicated lab network. Keep the Debian console and a Pi recovery path available during changes. Install Git, SSH, Python 3, Ansible Core, NetworkManager, iproute2, Open vSwitch, nftables, OpenSSL 3 and Docker Engine with Compose 2.24.4 or newer. The launcher checks installed services and does not provision a blank OS.

| Host | Before running the launcher |
|---|---|
| Debian VM | Give the VM a dedicated Ethernet adapter without a default route and separate Internet access. Use one local Docker context for OT and cloud. Rootless Docker is supported. Check cgroup v2 delegation for resource limits. |
| Raspberry Pi | Use healthy storage, system Docker with the iptables backend, `DOCKER-USER` and IPv4 forwarding. Keep a saved management Wi-Fi profile for the default route. Confirm SSH and sudo access. |
| Security server, optional | Provision Wazuh separately. No Wazuh server or Azure account is needed to run the process simulation. |

**Pi console.** With GitHub SSH access, create the standalone checkout once. Skip cloning if it exists. For a Pi without GitHub SSH access, use an authorized HTTPS clone or an existing checkout.

```bash
cd ~
git clone git@github.com:iiot-demon/iiot-lab-gateway.git
cd iiot-lab-gateway
git status --short
nmcli device status
ip -br addr
ip route
sudo dpkg --audit
df -h /
```

Resolve any incomplete package transactions and storage errors before deployment. Review the Pi inventory in `raspberry-host/host.ini`, `ovs-host/host.ini` and `gateway/host.ini`. The default dedicated interface is `eth0` with `192.168.10.1/24`. Keep management on `wlan0`. The baseline uses `wlan1` for the phone AP by default. If you have only one radio, review the [existing Wi-Fi option](https://github.com/iiot-demon/iiot-lab-gateway/blob/8c6e96f95ec4eb4112a320cc4301dac99da53bad/wifi-ap/README.md) and its isolation tradeoff before starting Scenario 1.

**Debian console.** The submodules use GitHub SSH URLs. Confirm access to all four repositories before cloning.

```bash
cd ~
git clone --recurse-submodules git@github.com:iiot-demon/iiot-project.git
cd iiot-project
git submodule status --recursive
ansible-galaxy collection install -r iiot-lab-infra/requirements.yml
ansible-galaxy collection install -r iiot-lab-cloud/requirements.yml
nmcli device status
ip route
docker context show
docker info
docker compose version
```

The dedicated adapter defaults to `enp0s8` with `192.168.10.2/24`. Check `iiot-lab-infra/debian-host/host.ini` and `iiot-lab-infra/ovs-host/inventory.ini` together. Avoid assigning the VM's NAT adapter to the lab. If Docker is rootless, run all Docker and launcher checks as the same user. Running `sudo docker` on Debian can select a different socket.

### 2. Establish the SSH path

The launcher defaults to `yhwach@192.168.10.1` and `iiot-lab-gateway` relative to the Pi user's home directory. Verify the SSH host key against the Pi console before accepting it. The launcher subsequently requires a known host key.

```bash
ssh yhwach@192.168.10.1 'cd ~/iiot-lab-gateway && git status --short && git rev-parse --short HEAD'
```

If Ethernet needs configuring or either end lacks its lab address, start with a verified Pi management address reachable from the VM. Set the overrides once in your Debian shell and append them to **each** launcher command until the default path works.

```bash
read -rp 'Pi management address: ' pi_host
read -rp 'Pi SSH user: ' pi_user
pi_args=(--gateway-host "$pi_host" --gateway-user "$pi_user" --gateway-repo iiot-lab-gateway)
ssh "$pi_user@$pi_host" 'id'
bash up.sh update-pi "${pi_args[@]}"
bash up.sh prepare "${pi_args[@]}"
```

For a Pi that already has the default Ethernet path, use the commands below. If you need the combined monitoring commands, check the [gateway revision](monitoring.md#gateway-revision) too.

```bash
cd ~/iiot-project
bash up.sh update-pi
bash up.sh prepare
```

Preparation checks Debian's selected daemon and Compose, starts OVS and brings up the dedicated profile when needed. The Pi checks the uplink, OVS, system Docker and Compose. If prompted, select the saved management Wi-Fi profile. Preparation does not launch a new stack, although starting Docker can resume containers with restart policies. A successful preparation alone does not establish live telemetry.

## Start the isolated baseline

On Debian, choose the default scenario only on the dedicated lab network. Skip this section for a direct secure start.

```bash
cd ~/iiot-project
bash up.sh
```

The launcher prepares the hosts, checks playbook syntax, starts the Debian OT and cloud layers, then the Pi services including the phone receiver and forwarder. The last check waits for a new non-retained gateway heartbeat. Open [Node-RED on Debian](http://127.0.0.1:1880/iiot).

To repeat only the baseline heartbeat check while the baseline is running:

```bash
cd ~/iiot-project/iiot-lab-cloud/insecure
ansible-playbook verify-live.yaml
```

## Start or switch to secure mode

1. Follow [certificate provisioning](../pki/README.md) once. Deploy only `infra` and `cloud` on Debian and `gateway` on the Pi under `~/.local/share/iiot-pki/`. Keep operator credentials on the admin workstation and CA keys offline. Check time synchronization.
2. Reserve a maintenance window. The switch stops gateway applications and the dedicated phone AP, changes Pi networking, detaches OT endpoints, stops the insecure cloud stack and applies Debian policy. A repeat deployment also interrupts running workloads.
3. Start the coordinated deployment from Debian. `bash secure/up.sh` is a compatibility entry point to the same workflow.

```bash
cd ~/iiot-project
bash up.sh secure
```

The launcher checks the PKI inputs and CA agreement before handover. It brings up secure cloud, OT and gateway services in that order. The [container controls](../secure/containers/README.md) are included. [Pi host hardening](https://github.com/iiot-demon/iiot-lab-gateway/blob/8c6e96f95ec4eb4112a320cc4301dac99da53bad/hardening/README.md) is a separate transaction. Test a second SSH login from each allowed management address before confirming that transaction.

### Accept a running secure lab

```bash
cd ~/iiot-project
bash up.sh verify
```

This repeats network, runtime and telemetry checks without a full redeployment. The cloud check requires a fresh `pi-gateway` heartbeat on `factory/ot/gateway/status` with temperature, level, heater and valve connected and no reported errors.

- Open [Node-RED](https://localhost:1880/iiot) on Debian with the `operator` client identity. The [research console](https://localhost:8080/) uses `simulation-operator`. Follow the [browser instructions](../pki/README.md) for the trust store, client certificates and simulation token.
- Check that readings advance. Check the three IoT streams independently of the four-device heartbeat.
- If security monitoring is installed, [verify alert delivery](monitoring.md#verify-the-path) separately. Neither dashboard proves that the other path works.

## Update an existing installation

Run on Debian. Review changes in the parent and each submodule before updating. Keep site-specific inventory changes backed up outside the checkout.

```bash
cd ~/iiot-project
git status --short
git submodule foreach --recursive 'git status --short'
git fetch origin
git switch main
git pull --ff-only
git submodule sync --recursive
git submodule update --init --recursive
bash up.sh update-pi
```

The updater compares the standalone Pi HEAD with the gateway commit recorded in the parent. It skips a Pi that already contains that commit, including local edits. Otherwise it sends a Git bundle over verified SSH to a clean compatible checkout. The Pi needs no Internet for this transfer. A successful transfer leaves a detached revision and preserves the Pi's local branches. It does not update services or copy PKI material. Review the Pi working tree even if the updater skipped it.

## Recovery and rollback

A failed stage leaves earlier changes in place. Record the stage and the first Ansible failure. Correct the cause and repeat the same scenario. For a partial secure deployment, rerun `bash up.sh secure` during the maintenance window.

| Symptom | First check |
|---|---|
| Missing submodule or playbook | On Debian run `git submodule status --recursive`. On the Pi check `git rev-parse HEAD` and the [required revision](monitoring.md#gateway-revision). |
| Pi has tracked edits or divergent history | Inspect `git status --short`, `git diff HEAD --stat` and `git branch -vv` on the Pi. Preserve intended work before another update. Avoid a hard reset. |
| Docker unavailable | Debian user daemon: `systemctl --user status docker`. Pi system daemon: `sudo journalctl -u docker -b --no-pager -n 50`. |
| Missing bundle or CA mismatch | Compare deployment generations, paths and clocks. Redistribute the matching host bundles. Never copy the authority to a workload. |
| Unexpected OVS port | Inspect `sudo ovs-vsctl show` on that host. Check the failed stage and ownership. The Pi mirror ports are intentional. Avoid deleting ports by pattern. |
| Firewall or link setup failed | Check `sudo journalctl -b -u iiot-s2 -u iiot-s2-links --no-pager -n 60` and the [network runbook](../secure/network/README.md). Never flush the entire ruleset. |
| Reboot or Docker restart broke telemetry | Check OVS, the selected Docker context and the RootlessKit namespace. Follow the network recovery steps to restore policy and reattach temporary endpoints, then verify again. |

To deliberately leave secure mode, run on Debian:

```bash
cd ~/iiot-project
bash up.sh rollback
```

This stops secure applications and removes managed Scenario 2 policy. Shared OVS infrastructure, named volumes, PKI, host hardening and independently managed monitoring remain. Review the Pi host firewall before starting a plaintext workload. Run `bash up.sh` separately if you intend to resume Scenario 1. Remove the IDS mirrors before a full OVS teardown as described in [monitoring recovery](monitoring.md#maintenance).
