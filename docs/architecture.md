# How the lab moves data

[Project home](../README.md) · [Operations](operations.md) · [Network policy](../secure/network/README.md) · [Security monitoring](monitoring.md)

The Debian VM hosts both ends of the experiment. The Pi between them is a separate machine. To reach the simulated cloud, a sensor reading leaves Debian, crosses the gateway and returns to Debian on a second logical network.

## Follow one temperature reading

```mermaid
sequenceDiagram
    participant Field as Temperature sensor
    participant Pi as Pi collector
    participant Edge as Pi broker
    participant F as Pi forwarder
    participant IT as Debian cloud broker
    participant UI as Node-RED
    Pi->>Field: Read input register 0
    Field-->>Pi: Temperature in hundredths of a degree
    Pi->>Edge: Publish factory/ot/temperature
    Edge-->>F: Deliver subscribed measurement
    F->>IT: Publish the same topic
    IT-->>UI: Update the process view
```

The controller also reads the sensors and controls the actuators. The Pi collector polls device state. The cloud analytics service consumes telemetry and produces advisory findings. It has no actuator control role. Its process anomaly model and threshold checks are separate from the signature-based network IDS.

| Endpoint | Scenario 2 address | Interaction |
|---|---|---|
| Temperature, level | `172.30.88.20`, `.21` | Modbus unit 1, input register 0, signed value divided by 100 for °C or percent |
| Heater, valve | `172.30.88.30`, `.31` | Coil 0, read function 1, write function 5 |
| Process controller | `172.30.20.40` | Polls sensors and issues actuator commands on TCP 5020 |
| Camera, environment, energy | `172.30.30.50`, `.51`, `.52` | Publish MQTT directly to the Pi broker endpoint |
| Gateway services | `172.30.40.10`, `.11`, `.12` | Broker, collector and forwarder on the Pi DMZ bridge |
| Cloud broker endpoint | `172.30.99.2` | Receives the forwarder's MQTT connection on TCP 1884 |

See the [Modbus register contract](https://github.com/iiot-demon/iiot-lab-devices/blob/0564f0cd56d6d0f5c405267b7752b65b2e567421/contracts/modbus-registers.yaml) for encodings. The coordinated lab uses device addresses on the overlay. Host-port mappings in standalone examples are separate deployment choices.

## MQTT authorization in Scenario 2

The broker maps each verified certificate common name to an ACL identity. The forwarder uses distinct identities for reading the edge broker and writing to the cloud broker.

| Producer | Topic or subscription | Consumer |
|---|---|---|
| `gateway-collector` | `factory/ot/temperature`, `factory/ot/level`, `factory/ot/heater`, `factory/ot/valve` | Edge forwarder |
| `gateway-collector` | `factory/ot/gateway/status` | Forwarder, then the cloud heartbeat check |
| Individual MQTT publishers | `factory/ot/camera/camera-01`, `factory/ot/environment/environment-01`, `factory/ot/energy/energy-01` | Edge forwarder |
| `gateway-forwarder-target` | `factory/ot/#` on the cloud broker | Analytics and Node-RED |
| `cloud-analytics` | `factory/analytics/#` | Node-RED |

A healthy heartbeat proves the collector and forwarding path for the four field devices. Verify each IoT publisher separately by checking that its readings advance in the UI. A retained value can outlive a disconnected producer.

## What crosses the cable

The dedicated Ethernet link uses `192.168.10.2/24` on Debian and `192.168.10.1/24` on the Pi. Both Open vSwitch tunnels use UDP 4789. VXLAN simulates two wires over this one link. In secure mode 802.1Q tags identify the zones carried by each wire.

| Wire or local bridge | Scenario 2 placement | Purpose |
|---|---|---|
| `br-sim` / `vxlan0` / VNI 100 | VLANs 10, 20, 30 | Field devices, controller and IoT publishers |
| `br-cloud` / `vxlan1` / VNI 200 | VLAN 60 | Gateway to IT broker |
| `br-iiot-s2` on Pi | VLAN 40, local | Gateway DMZ |
| `br-iiot-mgmt` on Debian | VLAN 50, local | Plant and simulator management, `172.30.89.0/24` |

Scenario 1 keeps the OT endpoints together on `172.30.88.0/24` and uses a separate cloud overlay. A controller exchange switched locally on Debian can bypass the Pi. In Scenario 2 the controller reaches the field zone through the Pi. Publishing to `172.30.88.1:1883` reaches the DMZ broker through destination NAT. The forwarder initiates the connection to the cloud broker. Direct OT-to-cloud routing is denied.

The management bridge for rootless Docker lives in the RootlessKit network namespace. The dedicated Ethernet and OVS policy live on the host. See [the full network runbook](../secure/network/README.md) for MTU, allowed connections, filter placement and recovery after a daemon restart.

## Security boundaries

- **Transport.** VXLAN and VLAN tags provide no encryption. The secure application profile uses mutual TLS. Ports 1883, 1884 and 5020 alone cannot identify whether the session uses TLS.
- **Authorization.** The collector is read-only by application design. The Modbus server trusts the protocol issuer and does not enforce separate per-function permissions for controller and collector. See [PKI limits and renewal](../pki/README.md).
- **Isolation.** The DMZ shares the Pi kernel. OT and IT share the Debian VM and the selected local Docker daemon. Administrators of those hosts remain trusted.
- **Visibility.** Suricata sees frames mirrored on the two Pi bridges. It cannot inspect encrypted Modbus commands or MQTT payloads. Use endpoint evidence for those questions. No application containers need the Docker socket for monitoring.
- **Management.** Tailscale carries the separate Pi-to-Wazuh connection in the reference deployment. Wazuh uses its own enrollment key. Joining the tailnet does not issue a workload certificate, grant SSH access by itself or replace MQTT authorization.
