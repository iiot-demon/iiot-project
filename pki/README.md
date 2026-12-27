# Scenario 2 PKI transport

The [Debian launcher](../README.md) coordinates the encrypted application profile and host-specific network setup. Schedule a maintenance window for the switch.

## 1. Provision certificates once on a trusted offline machine

Requires Python 3 and OpenSSL 3. Use a private path outside every checkout:

    python3 pki/pki.py init --out "$HOME/iiot-offline-ca"

Choose and securely store the CA passphrase. The script creates an encrypted
offline root and encrypted separate issuing keys for MQTT, Modbus, simulation,
and web, with 90-day per-workload leaf certificates. The default inventory
matches br-sim 172.30.88.0/24 and br-cloud 172.30.99.0/24; edit the explicit
ROLES inventory before issuance if those addresses or names change.

`authority/` contains CA keys: **never copy it to any workload**. Keep it
offline/backed up on encrypted media. Only copy the matching `deploy/<host>`
directory. The provisioning workstation temporarily holds the workload keys;
it is trusted for all workloads. Do not preserve unnecessary duplicates.
Distribute with SSH/SCP using verified host keys and preserve permissions.
Private leaf files are readable inside their own container, but host bundle
directories MUST remain 0700, and the scripts refuse exposed directories.
Only individual certificate/key files are bind-mounted read-only per service.
Do not place leaf bundles, token files or generated CA state in Git, Docker
build contexts, logs, or CI artifacts.

On Debian, copy the `infra` and `cloud` bundles to
`~/.local/share/iiot-pki/` (create the parent mode 0700). On the Pi, copy
only `gateway` to the same parent via the existing verified SSH path.
Keep `operator` on your administration workstation; never distribute its
keys to the Pi or cloud. Example from the CA provisioning machine, if it is
also Debian (otherwise use scp to the Debian workstation):

    install -d -m 700 ~/.local/share/iiot-pki
    cp -a ~/iiot-offline-ca/deploy/{infra,cloud} ~/.local/share/iiot-pki/
    ssh yhwach@192.168.10.1 'install -d -m 700 ~/.local/share/iiot-pki'
    scp -rp ~/iiot-offline-ca/deploy/gateway yhwach@192.168.10.1:.local/share/iiot-pki/

The issuing and root keys are not used at runtime. Confirm time synchronization.
Check the full offline export before transfer:

    python3 pki/pki.py verify --out "$HOME/iiot-offline-ca/deploy"

## 2. Start the encrypted application layers

From the Debian console as the Docker user, update the standalone gateway
checkout and run the coordinated switch. This validates the three bundles,
stops the insecure stacks and applies both networks before launching apps.

    git submodule update --init --recursive
    bash up.sh update-pi
    bash up.sh secure

For manual application-only startup first prepare both secure networks,
stop Scenario 1 apps and keep the OVS bridges and guard active.

Cloud and infra may also be started locally:

    IIOT_PKI_DIR="$HOME/.local/share/iiot-pki/cloud" bash iiot-lab-cloud/secure/lifecycle.sh up
    env IIOT_PKI_DIR="$HOME/.local/share/iiot-pki/infra" IIOT_DEVICES_REPO="$PWD/iiot-lab-devices" bash iiot-lab-infra/secure/lifecycle.sh up

On Pi:

    cd ~/iiot-lab-gateway
    sudo env IIOT_PKI_DIR="$HOME/.local/share/iiot-pki/gateway" bash secure/lifecycle.sh up

Each lifecycle supports preflight, up, verify and down. Down preserves volumes
and keys, and infra detaches only the existing OT endpoints. Failure stops the
launcher without attempting an automatic operational rollback. No legacy
plaintext listener is enabled by the new application profiles. Do not run
the insecure up script in parallel.

## 3. Coverage and remaining boundaries

| Path | PKI profile |
|---|---|
| Modbus controller / read-only collector to devices | Verified mTLS using PyModbus TLS, port 5020; server only trusts Modbus issuer |
| OT IoT publishers → gateway broker | MQTT mTLS; unique CN and topic-specific ACL |
| Collector → gateway; forwarder → gateway | Separate MQTT mTLS identities |
| Gateway forwarder → cloud | MQTT mTLS, existing 1884 overlay port; publish-only OT topics |
| Cloud analytics / Node-RED → broker | MQTT mTLS, restricted ACL |
| Plant / simulator internal management APIs | HTTPS mTLS, existing bearer token retained |
| Research console and Node-RED UI | Loopback HTTPS mTLS, unique operator certificate; Node-RED editor disabled |
| Analytics health API | Plain HTTP confined to container loopback; not published |
| Android UDP / Bluetooth | Not deployed as part of this PKI profile; do not run legacy sender/receiver |
| VXLAN, ARP, Wi-Fi underlay | Not encrypted by application PKI; separate VPN and segmentation work |
| Wazuh agent ↔ manager | Existing Wazuh secure agent channel; separate enrollment, not this CA |

The MQTT broker enforces topic ACLs by verified certificate Common Name.
Modbus uses dedicated protocol issuer trust, but does **not** yet have
server-side per-function authorization distinguishing controller and collector.
The collector application itself is read-only. Add network policy and Modbus
role authorization before calling this profile production-ready. Management
HTTP uses issuer trust plus the existing simulation token; it is not granular
RBAC. No private-key revocation/CRL/OCSP distribution is implemented yet.
No claim of full IEC 62443 compliance. Since traffic is encrypted, passive
Suricata can observe connection metadata but not Modbus writes or MQTT payloads;
its plaintext signatures require separate endpoint telemetry for equivalent detection.

To access the web UIs (on Debian or through an SSH tunnel to Debian), use the
operator bundle. Import its root CA into a dedicated browser trust store and
export the two separate client identities as password-protected PKCS#12 files:

    openssl pkcs12 -export -in operator/cert.pem -inkey operator/key.pem -out cloud-operator.p12
    openssl pkcs12 -export -in simulation-operator/cert.pem -inkey simulation-operator/key.pem -out sim-operator.p12

Run those commands in the protected *operator bundle directory*, with umask 077.
Access https://localhost:1880/iiot using the operator cert; access
https://localhost:8080/ using simulation-operator cert and the simulation-token
for the existing fault/ground-truth API. No browser validation bypass is required.

## 4. Renewals / recovery

Issue a fresh export with the same offline authority; this also creates a new
simulation token. Coordinate all workload changes in a maintenance window.

    python3 pki/pki.py issue --ca "$HOME/iiot-offline-ca/authority" --out "$HOME/iiot-renewal"

Keep the old export protected until rollback is complete; stop the PKI apps,
install the replacement bundles with matching permissions and restart. Never
overwrite live key files in place. The scripts refuse certs expiring within
24 hours. Treat stolen keys as compromised; remove the corresponding MQTT
ACL identity, contain the workload and rotate the affected trust domain as
needed. Full revocation and automatic renewal are future work.

## 5. Verification
Tests generate temporary identities and use loopback only; they reject invalid
server names, absent client certificates and unrelated protocol issuers.
CI also checks Compose and tests actual MQTT/Modbus integration in an isolated
runner. Live Pi/OVS acceptance and security policy validation are still required.

