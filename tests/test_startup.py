import sys

import pytest

from mdns_mirror import __main__ as entry
from mdns_mirror.rules import load_rules, network_names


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
    monkeypatch.setattr(entry, "run", lambda _rules, names: relayed.append(names))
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
    monkeypatch.setattr(entry, "run", lambda _rules, names: relayed.append(names))
    entry.main([])
    assert relayed == [["personal", "iot"]]
