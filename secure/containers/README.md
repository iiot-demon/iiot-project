# Secure scenario container hardening

The existing secure launcher uses the workload repositories' local Ansible
playbooks. It applies only to Scenario 2. First configure the
[network](../network/README.md) and [PKI](../../pki/README.md), stop Scenario 1
and run the existing launcher from the parent checkout on Debian:

    bash secure/up.sh --gateway-repo iiot-project/iiot-lab-gateway

Use the existing actual gateway checkout path if different. SSH access on
192.168.10.1 and the network design are unchanged by this change. Debian OT
and cloud share your selected local Docker daemon (including rootless).
Run the secure launcher as the normal Docker user. Host network and monitor
tasks alone use Ansible become.

| Layer | Container identities | Memory / CPU / PID bounds |
|---|---|---|
| OT | Separate UIDs 21001–21010 | 128–192 MiB / 0.5 CPU / 64–96 |
| Pi gateway | Broker 1883, collector 21101, forwarder 21102 | 128 MiB / 0.5 CPU / 64 |
| Cloud | Broker 1883, Node-RED 1000, analytics 21201 | 128–512 MiB / 0.5–1 CPU / 64–128 |

Each has a read-only root filesystem, no Linux capabilities, no-new-privileges,
Docker default seccomp, default AppArmor where supported, bounded logs, limited
temporary storage and per-service read-only certificate/secret files. Only
required persistent data volumes remain writable. No secret values in Compose
environment variables. Non-login service accounts live inside the images, not
in the Debian or Pi login database.

The OT and Pi gateway playbooks install a host-side monitoring timer.
The cloud playbook reports runtime compliance directly. These checks do not
perform active blocking or restart containers. See the gateway Wazuh guide for
optional journal collection and manager rule setup. No application container
gets Docker API access.

- [Device and OT hardening](../../iiot-lab-infra/hardening/README.md)
- [Pi host and container hardening](../../iiot-lab-gateway/hardening/README.md)
- [Cloud container hardening](../../iiot-lab-cloud/hardening/README.md)

Workload profiles are independent of Pi host-hardening's rollback transaction.
The user must first finish storage/package recovery and confirm the host policy.
Resource enforcement on rootless Docker requires cgroup v2 delegation; the
verifier explicitly reports missing controllers. CI exercises disposable rootless Debian OT and rootful gateway/cloud
Docker runners; lab acceptance on the real Pi and Debian VM remains required.
