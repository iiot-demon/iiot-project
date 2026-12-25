"""Validate the artifacts emitted by an actual Ansible prepare run."""
import argparse
import pathlib
import re
import xml.etree.ElementTree as ET

import yaml


def verify(root: pathlib.Path, profile: str, enabled: bool) -> None:
    xml = ET.parse(root / "ossec.conf.fragment.xml").getroot()
    assert xml.tag == "ossec_config"
    assert xml.find("client") is None and xml.find("agent") is None
    assert xml.find("active-response") is None
    inventory = xml.find("wodle[@name='syscollector']")
    for key in ("packages", "os", "network", "processes", "users", "groups", "services"):
        assert inventory.findtext(key) == "yes", key
    assert xml.findtext("sca/policies/policy") == str(root / "iiot-sca.yml")
    fim = xml.findall("syscheck/directories")
    assert fim and all(x.get("report_changes") == "no" for x in fim)
    files = [x.findtext("location") for x in xml.findall("localfile")]
    assert "/var/log/audit/audit.log" in files
    assert not any("/var/lib/docker" in x or "/flows.json" in x for x in files)
    assert ("/var/log/suricata/eve.json" in files) == enabled
    assert (xml.find("wodle[@name='docker-listener']") is not None) == enabled
    prefix_filters = [x.text for x in xml.findall("localfile/filter") if x.get("field") == "MESSAGE"]
    assert bool(prefix_filters) == enabled
    if profile == "gateway":
        assert "/tmp/example-gateway/runtime/security/events.jsonl" in files
    policy = yaml.safe_load((root / "iiot-sca.yml").read_text())
    assert policy["policy"]["id"] == f"iiot-{profile}"
    checks = policy["checks"]
    assert len({c["id"] for c in checks}) == len(checks)
    assert all(c["id"] >= 100000 and c["title"] and c["rules"] for c in checks)
    assert any("cloud segmentation guard" in c["title"] for c in checks) == (profile in ("debian", "gateway"))
    assert any("Suricata" in c["title"] for c in checks) == enabled
    assert any("Mosquitto" in c["title"] for c in checks) == enabled
    lines = (root / "iiot-audit.rules").read_text().splitlines()
    rules = [line for line in lines if line.strip() and not line.startswith("#")]
    assert rules and all(re.fullmatch(r"-w /[^ ]+ -p wa -k iiot_security_config", line) for line in rules)
    print(f"PASS: {profile} staged XML, SCA policy and audit rules")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=pathlib.Path)
    parser.add_argument("profile", choices=["debian", "gateway", "dmz", "it"])
    parser.add_argument("--optional", action="store_true")
    args = parser.parse_args()
    verify(args.directory, args.profile, args.optional)
