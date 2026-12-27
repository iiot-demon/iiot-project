# Verify Suricata and Wazuh on the gateway

[Project home](../README.md) · [Operations](operations.md) · [Architecture](architecture.md)

**Already enrolled?** Go straight to [Verify the path](#verify-the-path). An active agent proves that the Pi can contact the manager. To demonstrate alert delivery, match a single event on the Pi, manager and dashboard.

```mermaid
flowchart TD
    OT["br-sim mirror · iiot-ids-ot"] --> S["Passive Suricata on the Pi"]
    IT["br-cloud mirror · iiot-ids-cloud"] --> S
    S --> E["Alert-only eve.json"]
    E --> A["Pi Wazuh agent"]
    H["Host inventory, file checks and journal"] --> A
    A -->|"Tailscale · TCP 1514"| M["Wazuh manager"]
    M -->|"alerts.json"| F["Filebeat"]
    F --> I["Wazuh indexer"]
    I --> D["Threat Hunting · Events"]
```

The example uses a self-hosted Wazuh 4.14 all-in-one VM on Azure and one Pi agent named `iiot-gateway`. The Debian telemetry stack is independent. Substitute your own manager address and assigned agent ID. Keep deployment addresses, enrollment keys, dashboard passwords and private certificates out of Git and screenshots.

## Gateway revision

The combined commands came from [gateway PR #13](https://github.com/iiot-demon/iiot-lab-gateway/pull/13), which includes the [Pi firewall compatibility change](https://github.com/iiot-demon/iiot-lab-gateway/pull/12). The earlier gateway pin `1df96dd` lacks them. The parent updater only checks that the Pi contains the pin.

On the **Pi**, check the standalone repository:

```bash
cd ~/iiot-lab-gateway
git status --short
git rev-parse --short HEAD
grep -F 'monitoring-activate)' stack.sh
```

If the command exists, keep your current compatible checkout. If it is missing, review local changes first. For the specific older pin above, use the following reference revision on a clean Pi checkout with GitHub access. It includes that pin. The guard avoids moving a newer or divergent checkout backwards.

```bash
cd ~/iiot-lab-gateway
monitor_rev=8c6e96f95ec4eb4112a320cc4301dac99da53bad
git fetch origin refs/pull/13/head &&
  test -z "$(git status --porcelain)" &&
  git merge-base --is-ancestor HEAD "$monitor_rev" &&
  git switch --detach "$monitor_rev"
```

This detaches HEAD and preserves local branches. If any check fails, inspect the history and resolve it before continuing. For a newer parent release, use a checkout containing both its gateway pin and the monitoring commands. Do not edit the Debian submodule just to install the Pi sensor.

## Prepare the security server

Install or recover a [Wazuh 4.14 manager, indexer and dashboard](https://documentation.wazuh.com/4.14/quickstart.html) with Filebeat. The lab launcher does not provision this VM. The Wazuh 4.14 quickstart budgets 50 GB for 1–25 agents and 90 days of storage. Monitor free space and adjust retention for your event rate. On the **Wazuh server**, verify that the services have started, the root filesystem has free space and the agent name is available.

```bash
df -h / /var/ossec
sudo systemctl is-active wazuh-indexer wazuh-manager filebeat wazuh-dashboard
sudo ss -lntp | grep -E ':(1514|1515)\b'
sudo /var/ossec/bin/agent_control -l
tailscale ip -4
```

Join the Pi and server to the same trusted tailnet. Use the server's Tailscale IPv4 from the last command. Authorize only the required peers in Tailscale policy and on each host firewall.

| Source | Destination | Purpose |
|---|---|---|
| Pi | Manager TCP 1514 | Ongoing agent traffic |
| Pi | Manager TCP 1515 | Enrollment with `agent-auth`. Restrict again after use |
| Admin workstation | Dashboard TCP 443 | HTTPS administration using a trusted certificate |

The Pi initiates the connection. A Pi behind NAT needs no router port forward. Keep these Wazuh ports off the public Internet. The agent does not need public access to the indexer (9200) or API (55000). Test private access and a recovery path before changing Azure rules. See [Tailscale firewall guidance](https://tailscale.com/docs/reference/faq/firewall-ports).

## Configure the Pi

Start one [lab scenario](operations.md) first so the two gateway-owned OVS bridges exist. From the Pi checkout:

```bash
cd ~/iiot-lab-gateway
sudo ovs-vsctl list-ports br-sim
sudo ovs-vsctl list-ports br-cloud
bash stack.sh monitoring
```

This starts or updates `iiot-suricata.service`, verifies mirrors, stages the local monitoring files and configures a supported installed agent. An inactive agent stays stopped. An active agent restarts if the managed XML changes. The playbook validates the candidate configuration and can restore the previous file. Keep its backups private.

**Only for a missing agent.** If the result says staged only, configure the [signed Wazuh Linux APT repository](https://documentation.wazuh.com/4.14/installation-guide/wazuh-agent/wazuh-agent-package-linux.html) first. Use just the repository setup instructions. Pick an available 4.14 package compatible with the manager. The example below assumes a 4.14.12 manager and a matching package in the listing.

```bash
apt-cache madison wazuh-agent
bash stack.sh monitoring-install 4.14.12-1
```

The installer requires a fresh host without `/var/ossec`. Investigate partial installations with `sudo dpkg --audit`. Never remove an existing agent directory to pass the check.

### Enroll once

On the **Pi**, use the server address obtained above. Confirm that the manager and agent are both on the same trusted tailnet before exchanging credentials. Run these steps in the same shell.

```bash
read -rp 'Manager Tailscale IPv4: ' manager
tailscale ping --c=3 "$manager"
nc -zv -w 5 "$manager" 1514
nc -zv -w 5 "$manager" 1515
sudo grep -E '<(address|manager_address)>' /var/ossec/etc/ossec.conf
sudo test -s /var/ossec/etc/client.keys && echo 'Existing agent key found'
```

The TCP checks use netcat. A successful Tailscale ping alone does not establish that the services listen on those ports. An existing enrolled agent only needs 1514 for regular traffic.

1. With `sudoedit /var/ossec/etc/ossec.conf`, set the existing `<client>` → `<server>` → `<address>` to the manager's Tailscale IPv4. Use port 1514 and TCP. Update an explicit `<enrollment>` → `<manager_address>` if present. Preserve the existing XML and managed sections. If you changed the endpoint on a running agent, restart it after the change and check connectivity.
2. **Skip registration if a local key exists.** If the server already lists the name but the Pi has no key, resolve the identity mismatch with the manager administrator first. Do not print or commit `client.keys`.
3. For a **new** Pi with no existing registration, use the following command over the restricted tailnet. If your manager requires enrollment credentials or certificate verification, use its configured [agent-auth options](https://documentation.wazuh.com/4.14/user-manual/reference/tools/agent-auth.html). Keep secrets out of shell history.

```bash
sudo /var/ossec/bin/agent-auth -m "$manager" -A iiot-gateway
```

After successful enrollment, activate the local agent and enable startup:

```bash
cd ~/iiot-lab-gateway
bash stack.sh monitoring-activate
```

## Verify the path

### 1. Check the Pi sensor and log reader

```bash
cd ~/iiot-lab-gateway
bash stack.sh monitoring-verify
sudo systemctl is-active iiot-suricata.service wazuh-agent.service
sudo grep '^status' /var/ossec/var/run/wazuh-agentd.state
sudo wc -l /var/log/iiot-suricata/eve.json
sudo tail -n 15 /var/log/iiot-suricata/stats.log
```

Expect both services active and the state `connected`. A stopped agent can pass configuration checks. Look for **Local EVE collection verified** to confirm that the active log collector has the current EVE file open. The local verifier leaves server delivery untested.

Run the verifier twice during normal telemetry and compare `rx_packets` for both mirrors. A single nonzero count can be historical. A quiet `eve.json` is normal because only alerts are logged. The default profile follows the presence of `/etc/iiot-s2.nft`. Expect `baseline` for Scenario 1 or `secure` for Scenario 2. A profile name alone cannot prove the firewall is active.

### 2. Look for an alert on the server

On the **Wazuh server**:

```bash
sudo /var/ossec/bin/agent_control -lc
sudo grep -F '/var/log/iiot-suricata/eve.json' /var/ossec/logs/alerts/alerts.json | tail -3
```

Open **Threat Hunting → Events**, choose the matching agent and time range, and run this [Suricata filter](https://documentation.wazuh.com/4.14/proof-of-concept-guide/integrate-network-ids-suricata.html):

```text
rule.groups:suricata
```

For agent 001 the more specific query is `agent.id:"001" AND rule.id:"86601"`. Replace 001 with the ID from the manager. Expand an event and compare the agent, location, time and `data.alert.signature` with the Pi event. Wazuh rule 86601 classifies a Suricata alert. The sensor's own SID is `data.alert.signature_id`.

### 3. Optional delivery test for a quiet lab

Prefer an existing fresh alert. If none exists, this **writes one labeled synthetic record to the live lab EVE file** and can trigger configured notifications. Use only in an authorized test window with automated responses accounted for. It exercises collection, transport, decoding and indexing. It does not send packets, test a signature or prove live capture.

Run once on the **Pi** after confirming the log reader is active:

```bash
sudo python3 - <<'PY'
import datetime
import json
import os
import uuid

label = "IIOT SYNTHETIC " + uuid.uuid4().hex[:12]
event = {
    "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "event_type": "alert", "proto": "TCP",
    "src_ip": "192.0.2.10", "dest_ip": "192.0.2.20",
    "alert": {"action": "allowed", "gid": 1, "signature_id": 9900001,
              "rev": 1, "signature": label, "category": "Lab test", "severity": 3}
}
path = "/var/log/iiot-suricata/eve.json"
fd = os.open(path, os.O_APPEND | os.O_WRONLY | os.O_NOFOLLOW)
try:
    record = (json.dumps(event) + "\n").encode()
    if os.write(fd, record) != len(record):
        raise SystemExit("Incomplete test record")
finally:
    os.close(fd)
print(label)
PY
```

Copy the printed label. On the **server**, allow time for delivery and run:

```bash
read -rp 'Full IIOT SYNTHETIC label: ' label
test -n "$label" && sudo grep -F -- "$label" /var/ossec/logs/alerts/alerts.json | tail -1
```

Refresh the dashboard and match the same label under rule 86601. Record the time and label as test evidence. Do not treat this synthetic alert as an actual incident.

### 4. Check signatures independently

The [gateway IDS workflow](https://github.com/iiot-demon/iiot-lab-gateway/blob/8c6e96f95ec4eb4112a320cc4301dac99da53bad/.github/workflows/suricata.yml) runs the actual Suricata engine offline against generated packet captures for **both** profiles and checks expected alerts, allowed flows and payload exclusion. Review its signature tests alongside the capture counters and delivery test.

The [rule inventory](https://github.com/iiot-demon/iiot-lab-gateway/blob/8c6e96f95ec4eb4112a320cc4301dac99da53bad/suricata/README.md) distinguishes baseline Modbus write checks from secure-mode plaintext and destination checks. Encrypted application commands require endpoint telemetry. A live packet-to-dashboard claim requires a real sensor-generated alert matched across the path.

## Troubleshooting

| Observation | Next check |
|---|---|
| No increase in a mirror counter | Confirm traffic actually crosses that Pi bridge. Inspect `sudo ovs-vsctl show` and `sudo journalctl -u iiot-suricata -b -n 40 --no-pager`. Same-host traffic may bypass it. |
| Local event exists, manager has no matching alert | Check `sudo tail -n 40 /var/ossec/logs/ossec.log` on the Pi, the current file reader, TCP 1514 and the assigned agent ID. On the manager review decoding and the alert threshold. Rule 86601 is level 3 by default. |
| Manager has the alert, dashboard is empty | Clear unrelated pinned filters, select the correct time range and check clock synchronization. On the server check `sudo filebeat test output` and `sudo journalctl -u filebeat -n 40 --no-pager`. |
| Dashboard says it is not ready | Check indexer service logs, free space and inodes with `df -h` and `df -i`. A refusal on localhost port 9200 indicates an unavailable local endpoint. Never expose the indexer publicly as a workaround. |
| Package inventory works but no vulnerability findings appear | Check the manager's vulnerability detection setting and feed status. Zero visible findings does not prove a clean machine. |

## Maintenance

- Size the server for data retention **and** vulnerability feed updates. A full 30 GB OS disk can prevent the indexer and manager from starting. Check `sudo du -xhd2 /var/ossec/queue | sort -hr | head -20`. Distinguish the feed database from temporary downloads. Do not delete RocksDB `.sst` files. Back up or snapshot the server before disk maintenance.
- The [agent profile](https://github.com/iiot-demon/iiot-lab-gateway/blob/8c6e96f95ec4eb4112a320cc4301dac99da53bad/wazuh/README.md) also handles package inventory, selected file integrity checks and local configuration assessment. Firewall and container compliance messages depend on active producers. Collection alone does not create custom manager alerts for `IIOT_DENY` or `IIOT_CONTAINER_POLICY`.
- After switching scenarios, run `bash stack.sh monitoring-verify` on the Pi again. Reapply `bash stack.sh monitoring` if the local profile needs updating. Avoid adding the same log source via a second policy.
- To remove this profile's managed XML sections, run `bash stack.sh monitoring-remove` in the Pi checkout. It retains enrollment and independently configured sources. For a full bridge teardown, remove the sensor's owned mirrors first with `ansible-playbook -i suricata/host.ini suricata/playbooks/down.yaml -K`. Keep the bridges in place for normal scenario switches.
