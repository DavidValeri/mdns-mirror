import socket
import sys

import pytest

from mdns_mirror import __main__ as entry
from mdns_mirror import relay
from mdns_mirror.rules import load_rules, network_names


def _both_families(names):
    return {name: {socket.AF_INET, socket.AF_INET6} for name in names}


@pytest.mark.covers("mdns-mirror:story:26")
def test_invalid_yaml_is_rejected():
    with pytest.raises(ValueError, match="not valid YAML"):
        load_rules("rules: [unclosed")


@pytest.mark.covers("mdns-mirror:story:26")
def test_rule_missing_a_field_is_rejected():
    with pytest.raises(ValueError, match="missing a required field"):
        load_rules("rules:\n  - action: allow\n    source: personal\n")


@pytest.mark.covers("mdns-mirror:story:8")
def test_networks_are_the_names_the_rules_use_in_first_seen_order():
    rules = load_rules(
        "rules:\n"
        "  - action: allow\n    source: personal\n    output: iot\n"
        "  - action: allow\n    source: iot\n    output: personal\n"
        "  - action: allow\n    source: nas\n    output: personal\n"
    )
    assert network_names(rules) == ["personal", "iot", "nas"]


@pytest.mark.covers("mdns-mirror:story:7", "mdns-mirror:story:26")
def test_startup_stops_on_bad_rule_file_before_relaying(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    rules = tmp_path / "rules.yaml"
    rules.write_text("rules: [unclosed")
    relayed = []
    monkeypatch.setattr(entry, "run", lambda *a: relayed.append(a))
    with pytest.raises(SystemExit) as exit_info:
        entry.main(["--rules", str(rules)])
    assert exit_info.value.code == 1
    assert relayed == []


@pytest.mark.covers("mdns-mirror:story:26")
def test_startup_stops_when_rule_file_names_no_networks(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "platform", "linux")
    rules = tmp_path / "rules.yaml"
    rules.write_text("rules: []\n")
    relayed = []
    monkeypatch.setattr(entry, "run", lambda *a: relayed.append(a))
    with pytest.raises(SystemExit) as exit_info:
        entry.main(["--rules", str(rules)])
    assert exit_info.value.code == 1
    assert "names no networks" in capsys.readouterr().err
    assert relayed == []


@pytest.mark.covers("mdns-mirror:story:27")
def test_startup_names_interfaces_that_are_missing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "platform", "linux")
    rules = tmp_path / "rules.yaml"
    rules.write_text(
        "rules:\n"
        "  - action: allow\n    source: mdns-absent-0\n    output: mdns-absent-1\n"
    )
    relayed = []
    monkeypatch.setattr(entry, "run", lambda *a: relayed.append(a))
    with pytest.raises(SystemExit) as exit_info:
        entry.main(["--rules", str(rules)])
    assert exit_info.value.code == 1
    assert "mdns-absent-0, mdns-absent-1" in capsys.readouterr().err
    assert relayed == []


@pytest.mark.covers("mdns-mirror:story:8", "mdns-mirror:story:50")
def test_startup_relays_between_the_networks_the_rules_name(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    rules = tmp_path / "rules.yaml"
    rules.write_text("rules:\n  - action: allow\n    source: personal\n    output: iot\n")
    relayed = []
    monkeypatch.setattr(entry, "missing_interfaces", lambda names: [])
    monkeypatch.setattr(entry, "check_families", _both_families)
    monkeypatch.setattr(entry, "run", lambda _rules, families: relayed.append(list(families)))
    entry.main(["--rules", str(rules)])
    assert relayed == [["personal", "iot"]]


@pytest.mark.covers("mdns-mirror:story:7", "mdns-mirror:story:51")
def test_rules_default_to_the_path_the_image_mounts(tmp_path, monkeypatch):
    assert entry.DEFAULT_RULES == "/etc/mdns-mirror/rules.yaml"
    monkeypatch.setattr(sys, "platform", "linux")
    rules = tmp_path / "rules.yaml"
    rules.write_text("rules:\n  - action: allow\n    source: personal\n    output: iot\n")
    relayed = []
    monkeypatch.setattr(entry, "DEFAULT_RULES", str(rules))
    monkeypatch.setattr(entry, "missing_interfaces", lambda names: [])
    monkeypatch.setattr(entry, "check_families", _both_families)
    monkeypatch.setattr(entry, "run", lambda _rules, families: relayed.append(list(families)))
    entry.main([])
    assert relayed == [["personal", "iot"]]


@pytest.mark.covers("mdns-mirror:story:53")
def test_failed_duplicate_address_detection_is_not_treated_as_tentative(monkeypatch):
    # DAD-failed addresses also keep the tentative bit (0xc8 on Linux 6.x),
    # so the failure must be checked first or startup would wait for nothing.
    entries = [("fe80::1", 0x20, 0xC8, "rb")]
    monkeypatch.setattr(relay, "_inet6_entries", lambda: iter(entries))
    assert relay.link_local_state("rb") == "failed"


@pytest.mark.covers("mdns-mirror:story:53")
def test_tentative_link_local_address_is_reported_until_it_settles(monkeypatch):
    entries = [("fe80::1", 0x20, 0xC0, "rb")]
    monkeypatch.setattr(relay, "_inet6_entries", lambda: iter(entries))
    assert relay.link_local_state("rb") == "tentative"
    entries[0] = ("fe80::1", 0x20, 0x80, "rb")
    assert relay.link_local_state("rb") == "ready"


@pytest.mark.covers("mdns-mirror:story:52")
def test_network_with_neither_family_stops_startup(monkeypatch):
    monkeypatch.setattr(relay, "_inet6_entries", lambda: iter([]))
    monkeypatch.setattr(entry, "ipv4_address", lambda name: None)
    with pytest.raises(ValueError, match="network rb has neither"):
        entry.check_families(["rb"], timeout=0)


@pytest.mark.covers("mdns-mirror:story:53")
def test_tentative_address_that_never_settles_times_out(monkeypatch):
    monkeypatch.setattr(relay, "_inet6_entries", lambda: iter([("fe80::1", 0x20, 0xC0, "rb")]))
    monkeypatch.setattr(entry, "ipv4_address", lambda name: "192.168.20.2")
    with pytest.raises(ValueError, match="still tentative after 0 seconds"):
        entry.check_families(["rb"], timeout=0)
