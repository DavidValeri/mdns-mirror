import os
import platform
import shutil
import subprocess
import time

import pytest

netns_only = pytest.mark.skipif(
    not platform.system() == "Linux" or os.geteuid() != 0 or shutil.which("ip") is None,
    reason="needs Linux, root, and iproute2",
)

LISTENER_V4 = (
    "import socket,struct;s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);"
    "s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind(('',5353));"
    "s.setsockopt(socket.IPPROTO_IP,socket.IP_ADD_MEMBERSHIP,socket.inet_aton('224.0.0.251')+socket.inet_aton('192.168.20.10'));"
    "s.settimeout(5);print(s.recvfrom(9000)[0].hex())"
)
SENDER_V4 = (
    "import socket;s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);"
    "s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind(('',5353));"
    "s.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_IF,socket.inet_aton('192.168.10.10'));"
    "s.sendto(bytes.fromhex('000084000000000000000000'),('224.0.0.251',5353))"
)
ADVERTISEMENT_HEX = "000084000000000000000000"


def _ip(*args):
    subprocess.run(["ip", *args], check=True)


def _in_ns(ns, *args):
    return subprocess.run(["ip", "netns", "exec", ns, *args], check=True, capture_output=True, text=True)


@pytest.fixture
def build_topology():
    """Build ns-a and ns-b, each on its own network, joined through ns-relay.

    The relay's rb interface is the network under test. Its sysctls are set
    before the link comes up, so tests can turn IPv6 off or slow duplicate
    address detection.

    Every other link-local address is added with nodad, so the relay's startup
    wait never delays the sends in these tests. Only the duplicate-detection
    test leaves rb's link-local address to duplicate address detection.
    """
    names = ["ns-relay", "ns-a", "ns-b"]
    link_local = {"a0": "fe80::a0/64", "ra": "fe80::2a/64", "b0": "fe80::b0/64", "rb": "fe80::2b/64"}

    def build(rb_sysctls=(), rb_ipv4=True):
        for ns in names:
            _ip("netns", "add", ns)
        _ip("link", "add", "a0", "type", "veth", "peer", "name", "ra")
        _ip("link", "set", "a0", "netns", "ns-a")
        _ip("link", "set", "ra", "netns", "ns-relay")
        _ip("link", "add", "b0", "type", "veth", "peer", "name", "rb")
        _ip("link", "set", "b0", "netns", "ns-b")
        _ip("link", "set", "rb", "netns", "ns-relay")
        for key, value in rb_sysctls:
            _in_ns("ns-relay", "sh", "-c", f"echo {value} > /proc/sys/net/ipv6/conf/rb/{key}")
        rb_ipv6 = ("disable_ipv6", 1) not in rb_sysctls
        rb_dad = any(key == "dad_transmits" for key, _ in rb_sysctls)
        for ns, dev, v4 in (
            ("ns-a", "a0", "192.168.10.10/24"),
            ("ns-relay", "ra", "192.168.10.2/24"),
            ("ns-b", "b0", "192.168.20.10/24"),
            ("ns-relay", "rb", "192.168.20.2/24"),
        ):
            static = dev != "rb" or (rb_ipv6 and not rb_dad)
            if static:
                _in_ns(ns, "sh", "-c", f"echo 1 > /proc/sys/net/ipv6/conf/{dev}/addr_gen_mode")
            if dev != "rb" or rb_ipv4:
                _in_ns(ns, "ip", "addr", "add", v4, "dev", dev)
            if static and (dev != "rb" or rb_ipv6):
                _in_ns(ns, "ip", "addr", "add", link_local[dev], "dev", dev, "nodad")
            _in_ns(ns, "ip", "link", "set", dev, "up")

    yield build
    for ns in names:
        subprocess.run(["ip", "netns", "del", ns], check=False)


def _start_relay(tmp_path):
    rules = tmp_path / "rules.yaml"
    rules.write_text("rules:\n  - action: allow\n    source: ra\n    output: rb\n")
    return subprocess.Popen(
        ["ip", "netns", "exec", "ns-relay", "python3", "-m", "mdns_mirror", "--rules", str(rules)],
        env={**os.environ, "PYTHONPATH": os.path.abspath("src")},
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
    )


@netns_only
@pytest.mark.covers("mdns-mirror:story:52")
def test_network_without_ipv6_is_mirrored_over_ipv4_only(build_topology, tmp_path):
    build_topology(rb_sysctls=[("disable_ipv6", 1)])
    relay = _start_relay(tmp_path)
    try:
        time.sleep(1)
        listener = subprocess.Popen(
            ["ip", "netns", "exec", "ns-b", "python3", "-c", LISTENER_V4],
            stdout=subprocess.PIPE, text=True,
        )
        time.sleep(1)
        _in_ns("ns-a", "python3", "-c", SENDER_V4)
        out, _ = listener.communicate(timeout=15)
        assert out.strip() == ADVERTISEMENT_HEX
    finally:
        relay.terminate()
        _, err = relay.communicate(timeout=5)
    assert "network rb: IPv4 on, IPv6 off" in err


@netns_only
@pytest.mark.covers("mdns-mirror:story:52")
def test_network_with_neither_family_stops_startup(build_topology, tmp_path):
    build_topology(rb_sysctls=[("disable_ipv6", 1)], rb_ipv4=False)
    relay = _start_relay(tmp_path)
    try:
        _, err = relay.communicate(timeout=15)
    finally:
        relay.kill()
    assert relay.returncode == 1
    assert "network rb has neither" in err


@netns_only
@pytest.mark.covers("mdns-mirror:story:53")
def test_startup_waits_for_tentative_link_local_address(build_topology, tmp_path):
    # Five DAD probes at the default one-second interval keep the new
    # link-local address tentative for about five seconds after link up.
    build_topology(rb_sysctls=[("dad_transmits", 5)])
    relay = _start_relay(tmp_path)
    try:
        time.sleep(8)
    finally:
        relay.terminate()
        _, err = relay.communicate(timeout=5)
    waiting = err.index("waiting for the IPv6 link-local address on rb")
    ready = err.index("network rb: IPv4 on, IPv6 on")
    assert waiting < ready
