# IIoT lab startup

Run the lab from the **Debian VM console** as your normal Docker user. The
Pi only needs its independent `~/iiot-lab-gateway` checkout. Both Debian
stacks share one selected local Docker daemon, including rootless Docker.

## Update an existing installation

Review local edits first. On Debian, from the project directory:

```bash
git fetch origin
git switch main
git pull --ff-only
git submodule sync --recursive
git submodule update --init --recursive
bash up.sh update-pi
```

The optional last command checks the Pi over verified SSH. If its current
commit already includes the pin, it skips the transfer and leaves local
edits alone. Review those edits before running playbooks. Otherwise it
requires a clean tracked worktree and sends the pinned gateway Git history
over a second SSH connection. The Pi needs Ethernet but no internet.
It refuses divergent history and rechecks edits before switching to a
detached revision. Local branches stay intact. Deployment bundles stay
on their respective hosts. You can also update the Pi's standalone gateway
checkout on `main` directly. No parent repository or symlinks on the Pi.

## Run the scenarios

```bash
bash up.sh prepare
bash up.sh                 # default Scenario 1, intentionally insecure
bash up.sh secure          # switch to Scenario 2, or start directly
bash up.sh verify          # repeat secure acceptance checks without redeploying
```

Each startup includes preparation. You can stop after either scenario.
Use a dedicated lab network. If Scenario 2 is already partially installed,
continue with `bash up.sh secure`. To deliberately return to the insecure
baseline, read the rollback section below.

- **Prepare** checks the Debian interface and Docker context, starts the
  existing user daemon when needed on the standard rootless socket, starts
  OVS, and brings up the dedicated Debian Ethernet profile if missing.
  Over SSH the Pi checks its uplink, starts installed OVS and system Docker,
  and checks Compose. If Wi-Fi has no default route, enter the name of the
  saved uplink profile when prompted. Use the existing management Wi-Fi,
  not the phone AP. Preparation does not launch application stacks, but
  starting Docker may restart previously configured containers.
- **Insecure** uses the original Ethernet, OVS, simulation, cloud, Pi broker,
  collector, phone AP and forwarder plays. It checks fresh telemetry before
  reporting success. The dashboard is at http://127.0.0.1:1880/iiot.
- **Secure** requires the three [PKI bundles](pki/README.md). It checks
  certificate validity and CA agreement before handover. During a maintenance
  window it stops gateway applications and the dedicated phone AP, configures
  Pi VLANs, detaches existing OT workloads and their owned ports, removes
  Scenario 1 cloud containers and applies Debian network policy. It then
  starts cloud, OT and gateway with mTLS and [hardening](secure/containers/README.md).
  Named volumes and the original PKI bundles are retained. Rerunning secure
  also interrupts existing secure OT and gateway services.
  `bash secure/up.sh` selects this same workflow.
- **Verify** checks the live [network](secure/network/README.md), container
  restrictions and a fresh encrypted heartbeat with all four devices connected.
  See [operator access](pki/README.md) for the mTLS dashboard.

### Prerequisites and SSH

Use a trusted checkout, Ansible Core, NetworkManager, iproute2, Open vSwitch,
nftables, Docker Engine with Compose 2.24.4+ and OpenSSL. Install the two
Debian Ansible collections once if needed:

```bash
ansible-galaxy collection install -r iiot-lab-infra/requirements.yml
ansible-galaxy collection install -r iiot-lab-cloud/requirements.yml
```

The Pi uses system Docker, iptables with DOCKER-USER and IPv4 forwarding.
Check your inventory names before starting. Confirm the SSH host key for
`yhwach@192.168.10.1` separately. Use `--gateway-host HOST`, `--gateway-user USER`
or `--gateway-repo PATH` on any command to override defaults. SSH and
Ansible sudo passwords are prompted interactively. If Pi Ethernet needs
reconfiguration, connect via its management Wi-Fi IP or use the Pi console.
A unit failure or missing saved Wi-Fi profile needs operator attention.
The launcher does not install a second Docker daemon or alter SSH hardening.

### Rollback

`bash up.sh rollback` stops secure apps, removes managed Scenario 2 network
policy and leaves the shared OVS infrastructure, volumes and PKI in place.
It does not start plaintext applications. Then run `bash up.sh` to restore
the original overlays and start Scenario 1. Host hardening, Wazuh and
Suricata have separate lifecycles. Review any separately installed host
firewall policy for compatibility before changing scenarios.

This is a staged operation across two hosts. A failure reports the stage
and leaves completed changes in place. Correct the error and rerun the
requested scenario. No automatic downgrade or cross-host rollback is attempted.
