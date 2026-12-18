import sys

import pytest

from mdns_mirror import __main__ as entry
from mdns_mirror.rules import check_networks, load_rules


@pytest.mark.covers("mdns-mirror:story:26")
def test_invalid_yaml_is_rejected():
    with pytest.raises(ValueError, match="not valid YAML"):
        load_rules("rules: [unclosed")


@pytest.mark.covers("mdns-mirror:story:26")
def test_rule_missing_a_field_is_rejected():
    with pytest.raises(ValueError, match="missing a required field"):
        load_rules("rules:\n  - action: allow\n    source: personal\n")


@pytest.mark.covers("mdns-mirror:story:27")
def test_rule_naming_unknown_network_is_rejected():
    rules = load_rules("rules:\n  - action: allow\n    source: personal\n    output: garage\n")
    with pytest.raises(ValueError, match="garage"):
        check_networks(rules, ["personal", "iot"])


@pytest.mark.covers("mdns-mirror:story:8")
def test_rules_naming_only_known_networks_pass():
    rules = load_rules("rules:\n  - action: allow\n    source: personal\n    output: iot\n")
    check_networks(rules, ["personal", "iot"])


@pytest.mark.covers("mdns-mirror:story:7", "mdns-mirror:story:26")
def test_startup_stops_on_bad_rule_file_before_relaying(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    rules = tmp_path / "rules.yaml"
    rules.write_text("rules: [unclosed")
    relayed = []
    monkeypatch.setattr(entry, "run", lambda *a: relayed.append(a))
    with pytest.raises(SystemExit) as exit_info:
        entry.main(["--rules", str(rules), "personal", "iot"])
    assert exit_info.value.code == 1
    assert relayed == []


@pytest.mark.covers("mdns-mirror:story:27")
def test_startup_stops_on_unknown_network_before_relaying(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    rules = tmp_path / "rules.yaml"
    rules.write_text("rules:\n  - action: allow\n    source: personal\n    output: garage\n")
    relayed = []
    monkeypatch.setattr(entry, "run", lambda *a: relayed.append(a))
    with pytest.raises(SystemExit) as exit_info:
        entry.main(["--rules", str(rules), "personal", "iot"])
    assert exit_info.value.code == 1
    assert relayed == []


@pytest.mark.covers("mdns-mirror:story:27")
def test_startup_names_interfaces_that_are_missing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "platform", "linux")
    rules = tmp_path / "rules.yaml"
    rules.write_text("rules: []\n")
    relayed = []
    monkeypatch.setattr(entry, "run", lambda *a: relayed.append(a))
    with pytest.raises(SystemExit) as exit_info:
        entry.main(["--rules", str(rules), "mdns-absent-0", "mdns-absent-1"])
    assert exit_info.value.code == 1
    assert "mdns-absent-0, mdns-absent-1" in capsys.readouterr().err
    assert relayed == []


@pytest.mark.covers("mdns-mirror:story:8")
def test_network_arguments_without_rename_are_used_as_is():
    assert entry.parse_networks(["personal", "iot"]) == (["personal", "iot"], [])


@pytest.mark.covers("mdns-mirror:story:8")
def test_rename_argument_uses_new_name_and_records_the_rename():
    assert entry.parse_networks(["eth0=personal", "eth1=home-assistant"]) == (
        ["personal", "home-assistant"],
        [("eth0", "personal"), ("eth1", "home-assistant")],
    )


@pytest.mark.covers("mdns-mirror:story:8")
def test_rename_to_a_name_longer_than_fifteen_characters_is_rejected():
    with pytest.raises(ValueError, match="invalid rename"):
        entry.parse_networks(["eth0=stonecrop-health"])


@pytest.mark.covers("mdns-mirror:story:8")
def test_rename_with_empty_old_name_is_rejected():
    with pytest.raises(ValueError, match="invalid rename"):
        entry.parse_networks(["=personal"])


@pytest.mark.covers("mdns-mirror:story:8")
def test_rename_runs_down_rename_up_for_each_interface(monkeypatch):
    commands = []

    class Done:
        returncode = 0
        stderr = ""

    monkeypatch.setattr(entry.subprocess, "run", lambda cmd, **kw: commands.append(cmd) or Done())
    entry.rename_interfaces([("eth0", "personal")])
    assert commands == [
        ["ip", "link", "set", "dev", "eth0", "down"],
        ["ip", "link", "set", "dev", "eth0", "name", "personal"],
        ["ip", "link", "set", "dev", "personal", "up"],
    ]


@pytest.mark.covers("mdns-mirror:story:8")
def test_rename_failure_names_the_interface(monkeypatch):
    class Failed:
        returncode = 2
        stderr = "RTNETLINK answers: File exists\n"

    monkeypatch.setattr(entry.subprocess, "run", lambda cmd, **kw: Failed())
    with pytest.raises(ValueError, match="could not rename eth0 to personal: RTNETLINK answers: File exists"):
        entry.rename_interfaces([("eth0", "personal")])


@pytest.mark.covers("mdns-mirror:story:8")
def test_startup_renames_before_relaying_and_relays_under_new_names(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    rules = tmp_path / "rules.yaml"
    rules.write_text("rules:\n  - action: allow\n    source: personal\n    output: iot\n")
    renamed = []
    relayed = []
    monkeypatch.setattr(entry, "rename_interfaces", lambda pairs: renamed.extend(pairs))
    monkeypatch.setattr(entry, "missing_interfaces", lambda names: [])
    monkeypatch.setattr(entry, "run", lambda rules_, names: relayed.append(names))
    entry.main(["--rules", str(rules), "eth0=personal", "eth1=iot"])
    assert renamed == [("eth0", "personal"), ("eth1", "iot")]
    assert relayed == [["personal", "iot"]]
