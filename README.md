# IIoT project — Scenario 1

One interactive launcher for the distributed lab. Run it on Debian as the
normal Docker application user (not as root).

## Prepare once

Clone the project with its submodules, or update an existing checkout after
reviewing local changes:

```bash
git pull --ff-only
git submodule sync --recursive
git submodule update --init --recursive
ansible-galaxy collection install -r iiot-lab-infra/requirements.yml
ansible-galaxy collection install -r iiot-lab-cloud/requirements.yml
```

The three deployment submodules are pinned to compatible commits. The device
submodule retains its existing pin. On the Pi, update the existing independent
gateway checkout (do not discard local inventory changes):

```bash
cd ~/iiot-lab-gateway
git pull --ff-only
```

Set the Debian interface in the two infra inventories and Pi settings in its
existing inventories. Ensure the dedicated physical Ethernet cable is connected,
OVS/Docker packages are installed, rootful OT Docker is reachable under sudo,
and the normal user's cloud Docker context/socket is running. Stop legacy
routed deployments before migration. Verify the Pi's SSH host key on a manual
connection; the launcher never bypasses host-key checking.

## Start the entire lab

On Debian:

```bash
./up.sh
```

This defaults to SSH to `yhwach@192.168.10.1` and the Pi checkout
`~/iiot-lab-gateway`. For first-time or changed Pi Ethernet configuration
use the Pi's actual Wi-Fi management IP, reachable from Debian:

```bash
./up.sh --gateway-host 192.168.0.62
```

Optional: `--gateway-user USER`, `--gateway-repo PATH`. The launcher verifies
the remote checkout contains the pinned gateway commit. It never pulls,
resets, or changes the Pi checkout automatically. It uses SSH with a PTY,
so Debian sudo, Pi sudo, SSH and Wi-Fi prompts stay interactive.

### Dependency order

1. Validate local Ansible syntax.
2. [Infra](iiot-lab-infra/insecure/README.md): Debian Ethernet, OT/cloud OVS
   overlays and guard, then OT containers.
3. [Cloud](iiot-lab-cloud/insecure/README.md): rootless/current-user Mosquitto,
   Node-RED and analytics on the already-configured overlay.
4. [Gateway](iiot-lab-gateway/insecure/README.md): remote Pi underlay, OVS,
   MQTT broker, Modbus collector, Wi-Fi receiver and cloud forwarder; live
   Modbus probe.
5. Cloud subscribes inside Mosquitto and checks a fresh non-retained gateway
   heartbeat reporting all four devices connected, no reported errors.

The cloud must be ready before starting the Pi's cloud forwarding checks.
The phone is not started remotely: join IIOT-LAB and open its UDP sender for
accelerometer telemetry. Dashboard: http://127.0.0.1:1880/iiot.

Each startup stage invokes Ansible. Bash is only a thin interactive launcher
across local and remote hosts. No env files, legacy lab scripts, or duplicated
network configuration. This is a fail-fast sequence, **not a distributed
transaction**: if a stage fails, earlier stages remain running; fix the error
and rerun. Existing image build/pull policies remain unchanged in each repo.
The lab uses deliberately unauthenticated telemetry; keep it on controlled
networks and retain its segmentation guards.

## Scenario 2 — PKI transport profile
An opt-in encrypted application deployment is described in [pki/README.md](pki/README.md).
It does not replace the Scenario 1 launcher or claim full secure-scenario completion.

[Scenario 2 network setup and verification](secure/network/README.md) — run before the PKI launcher on Debian and the Pi.

[Scenario 2 container hardening](secure/containers/README.md) — automatically
applied by the secure application launcher after network and PKI setup.

## Scenario 2 (secure)

Follow the [network](secure/network/README.md), [PKI](pki/README.md) and
[container hardening](secure/containers/README.md) guides. The secure launcher
uses the current Debian Docker context for both OT and cloud, including rootless
Docker. The Pi retains its own rootful daemon.
