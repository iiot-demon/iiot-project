# Industrial IoT security lab

Run a simulated industrial process on a Debian VM, collect its telemetry on a Raspberry Pi and compare two ways to protect the same plant. The controller reads the temperature and level sensors and drives a heater and a valve. A separate set of simulated IoT devices publishes MQTT measurements. Operators can follow the process in Node-RED and investigate security events in Wazuh.

**Start here** · [Install and operate the lab](docs/operations.md) · [Architecture and data flows](docs/architecture.md) · [Verify Suricata and Wazuh](docs/monitoring.md)

```mermaid
flowchart LR
    subgraph Debian["Debian VM"]
        OT["Simulated plant and IoT publishers"]
        IT["Cloud broker, analytics and Node-RED"]
    end
    subgraph Pi["Raspberry Pi"]
        GW["Collector, broker and forwarder"]
        IDS["Suricata and Wazuh agent"]
    end
    OT -->|"Modbus readings and MQTT"| GW
    GW -->|"MQTT telemetry"| IT
    GW -.->|"Mirrored bridge traffic"| IDS
    IDS -->|"Security events over Tailscale"| SIEM["Self-hosted Wazuh on Azure"]
```

The **lab cloud** runs on Debian and displays process telemetry. The **security server** runs separately and receives events from the Pi. The plant scenarios can run without that server.

## Choose a scenario

| | Scenario 1 · baseline | Scenario 2 · secure |
|---|---|---|
| Start on Debian | `bash up.sh` | `bash up.sh secure` |
| Industrial network | Flat OT segment, separate cloud overlay | VLANs, OVS port policy, routed filtering and a Pi-local DMZ |
| Application traffic | Plaintext Modbus and MQTT | Mutual TLS for Modbus, MQTT and operator interfaces, with per-identity MQTT permissions |
| Workloads | Baseline Compose services and phone receiver | Restricted service identities, read-only roots and runtime checks. Phone receiver excluded |
| Operator view on Debian | [HTTP dashboard](http://127.0.0.1:1880/iiot) | [HTTPS dashboard](https://localhost:1880/iiot) with the operator certificate |
| Passive IDS when installed | Includes unexpected Modbus writes visible at the Pi | Checks visible endpoints, ports and plaintext where TLS is expected |

Use a dedicated, isolated lab link. Scenario 1 intentionally exposes plaintext protocols. Scenario 2 is a lab configuration with [documented limits](docs/architecture.md#security-boundaries).

## Run the scenarios

From the **Debian VM console** as the normal Docker user, after [first-time setup](docs/operations.md#first-time-setup):

```bash
cd ~/iiot-project
bash up.sh prepare
```

Choose one start command from the table. Both include preparation. You can start Scenario 2 directly with the [PKI bundles](pki/README.md). Switching or reapplying secure mode interrupts workloads. Allow a maintenance window.

For an existing secure deployment, run `bash up.sh verify`. Look for a fresh heartbeat reporting all four devices healthy. [Verify monitoring separately](docs/monitoring.md#verify-the-path) to establish whether security alerts reach the dashboard.

## Find the right instructions

| Task | Guide |
|---|---|
| Clone, update the standalone Pi, start, recover or roll back | [Operations](docs/operations.md) |
| Trace a reading and locate a service or MQTT topic | [Architecture](docs/architecture.md) |
| Review VLANs, firewall rules and rootless networking | [Network runbook](secure/network/README.md) |
| Issue, distribute and renew certificates or configure browser access | [PKI and operator access](pki/README.md) |
| Check service UIDs, secret mounts and resource controls | [Container hardening](secure/containers/README.md) |
| Apply Pi SSH, firewall and audit controls with a recovery timer | [Gateway host hardening](https://github.com/iiot-demon/iiot-lab-gateway/blob/8c6e96f95ec4eb4112a320cc4301dac99da53bad/hardening/README.md) |
| Enroll a Pi, test IDS delivery or troubleshoot an empty Wazuh search | [Gateway monitoring](docs/monitoring.md) |

The Pi needs only its standalone gateway checkout. Its host hardening and monitoring have separate lifecycles. **Check the [gateway revision](docs/monitoring.md#gateway-revision) before using the combined monitoring commands.**

## Repository map

This repository provides [the launcher](up.sh), PKI tooling, acceptance tests and Git submodule pins. Use the pinned revisions together. Individual component branches can move independently.

| Repository | Responsibility |
|---|---|
| [iiot-lab-devices](https://github.com/iiot-demon/iiot-lab-devices) | Physical model, process controller, device implementations and protocol contracts |
| [iiot-lab-infra](https://github.com/iiot-demon/iiot-lab-infra) | Debian interfaces, OVS, OT containers and their network attachments |
| [iiot-lab-gateway](https://github.com/iiot-demon/iiot-lab-gateway) | Pi network, collection, forwarding, hardening, IDS and Wazuh agent |
| [iiot-lab-cloud](https://github.com/iiot-demon/iiot-lab-cloud) | IT broker, advisory analytics and Node-RED |

## Update an existing installation

Follow the [update procedure](docs/operations.md#update-an-existing-installation) to check local changes and synchronize the pins. The Pi updater preserves a checkout that already contains the required revision.

## Rollback

`bash up.sh rollback` stops secure workloads and removes managed Scenario 2 network policy. Starting plaintext applications requires a separate, deliberate `bash up.sh`. See [recovery and rollback](docs/operations.md#recovery-and-rollback) before switching.
