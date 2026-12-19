"""Command-line entry point: python -m mdns_mirror.

Usage:
    python -m mdns_mirror [--rules RULES.yaml] [--verbose]

The rules default to DEFAULT_RULES, the path the container image mounts them
at. The networks are the networks the rule file names, and each must be a
container interface. Validates the rule file first. If it's invalid, names
no networks, names a network with no container interface, or names a network
with neither an IPv4 address nor a link-local IPv6 address, the program exits
before relaying anything. A tentative IPv6 address is waited for at startup.
"""

import argparse
import logging
import socket
import sys
import time

from mdns_mirror.relay import ipv4_address, link_local_state, run
from mdns_mirror.rules import load_rules, network_names

log = logging.getLogger("mdns_mirror")

DEFAULT_RULES = "/etc/mdns-mirror/rules.yaml"
# How long startup waits for a tentative IPv6 link-local address, in seconds.
LINK_LOCAL_TIMEOUT = 10


def missing_interfaces(names):
    """Return the names that don't match an interface in this container.

    Args:
        names: Network names, as the container interfaces are named.

    Returns:
        A list of names with no matching interface.
    """
    missing = []
    for name in names:
        try:
            socket.if_nametoindex(name)
        except OSError:
            missing.append(name)
    return missing


def check_families(names, timeout=LINK_LOCAL_TIMEOUT):
    """Work out which IP families each network has, waiting for IPv6 to settle.

    A network needs an IPv4 address, a usable IPv6 link-local address, or
    both. A link-local address that is still tentative is waited for, up to
    `timeout` seconds, while duplicate address detection finishes. Each
    network's families are logged.

    Args:
        names: Network names, as the container interfaces are named.
        timeout: Seconds to wait for a tentative link-local address.

    Returns:
        A dict mapping each network name to the set of IP families it has.

    Raises:
        ValueError: If a network has neither family, duplicate address
            detection failed, or the wait timed out. The message names the network.
    """
    families = {}
    for name in names:
        state = link_local_state(name)
        if state == "tentative":
            log.info("waiting for the IPv6 link-local address on %s to pass duplicate address detection", name)
            deadline = time.monotonic() + timeout
            while state == "tentative" and time.monotonic() < deadline:
                time.sleep(0.1)
                state = link_local_state(name)
            if state == "tentative":
                raise ValueError(f"the IPv6 link-local address on {name} is still tentative after {timeout} seconds")
        if state == "failed":
            raise ValueError(f"duplicate address detection failed for the IPv6 link-local address on {name}")
        present = set()
        if ipv4_address(name) is not None:
            present.add(socket.AF_INET)
        if state == "ready":
            present.add(socket.AF_INET6)
        if not present:
            raise ValueError(f"network {name} has neither an IPv4 address nor a usable IPv6 link-local address")
        log.info(
            "network %s: IPv4 %s, IPv6 %s", name,
            "on" if socket.AF_INET in present else "off",
            "on" if socket.AF_INET6 in present else "off",
        )
        families[name] = present
    return families


def main(argv=None):
    """Parse arguments, validate the rules, then start the relay.

    Args:
        argv: Command-line arguments without the program name. Defaults to
            sys.argv[1:] when None.

    Raises:
        SystemExit: On bad arguments, an unsupported platform, an invalid
            rule file, or a missing interface. The exit status is nonzero in
            each case.
    """
    parser = argparse.ArgumentParser(prog="mdns-mirror")
    parser.add_argument(
        "--rules",
        default=DEFAULT_RULES,
        help=f"path to the rules YAML file (default: {DEFAULT_RULES})",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log every mirror decision")
    args = parser.parse_args(argv)

    # Startup messages are INFO and show by default. Per-message decisions
    # are DEBUG and only show with --verbose.
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    # The relay depends on Linux-only socket options, such as SO_BINDTODEVICE.
    if not sys.platform.startswith("linux"):
        parser.error("mdns-mirror only runs on Linux")

    try:
        with open(args.rules) as f:
            rules = load_rules(f.read())
        names = network_names(rules)
        if not names:
            raise ValueError("the rule file names no networks, so there is nothing to mirror")
    except (OSError, ValueError) as error:
        parser.exit(1, f"mdns-mirror: {error}\n")

    absent = missing_interfaces(names)
    if absent:
        parser.exit(
            1,
            f"mdns-mirror: no network interface named {', '.join(absent)} in this container. "
            "Check the container's network attachments and the interface_name values in the "
            "Compose file.\n",
        )

    try:
        families = check_families(names)
    except ValueError as error:
        parser.exit(1, f"mdns-mirror: {error}\n")

    log.info("mirroring mDNS between %s with %d rules", ", ".join(names), len(rules))
    run(rules, families)


if __name__ == "__main__":
    main()
