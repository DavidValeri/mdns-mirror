"""Command-line entry point: python -m mdns_mirror.

Usage:
    python -m mdns_mirror --rules RULES.yaml ETH0 ETH1 [...] [--verbose]
    python -m mdns_mirror --rules RULES.yaml eth0=personal eth1=iot [...]

An argument of the form OLD=NEW renames the container interface OLD to NEW
before the relay starts, so rules can use readable network names.

Validates the rule file first. If it's invalid, or names a network that
isn't listed, the program exits before relaying anything.
"""

import argparse
import logging
import re
import socket
import subprocess
import sys

from mdns_mirror.relay import run
from mdns_mirror.rules import check_networks, load_rules

log = logging.getLogger("mdns_mirror")

NETWORK_NAME = re.compile(r"[A-Za-z0-9_-]{1,15}")


def parse_networks(args):
    """Split network arguments into the names to use and the renames to apply.

    Args:
        args: Network arguments as given on the command line. Each is either
            a bare interface name or OLD=NEW to rename OLD to NEW.

    Returns:
        A tuple (names, renames). `names` is the list of network names the
        relay and rules use. `renames` is a list of (old, new) pairs to apply.

    Raises:
        ValueError: If a new name is not 1 to 15 letters, digits, hyphens, or
            underscores, or if an OLD=NEW argument has an empty side.
    """
    names = []
    renames = []
    for arg in args:
        if "=" not in arg:
            names.append(arg)
            continue
        old, new = arg.split("=", 1)
        if not old or not NETWORK_NAME.fullmatch(new):
            raise ValueError(
                f"invalid rename {arg!r}: the new name must be 1 to 15 letters, digits, "
                "hyphens, or underscores"
            )
        renames.append((old, new))
        names.append(new)
    return names, renames


def rename_interfaces(renames):
    """Rename container interfaces, bringing each one down and back up.

    Args:
        renames: (old, new) pairs, as returned by parse_networks.

    Raises:
        ValueError: If `ip` fails to rename an interface. The message names
            the interface and includes the error from `ip`.
    """
    for old, new in renames:
        steps = [
            ["ip", "link", "set", "dev", old, "down"],
            ["ip", "link", "set", "dev", old, "name", new],
            ["ip", "link", "set", "dev", new, "up"],
        ]
        for command in steps:
            result = subprocess.run(command, capture_output=True, text=True)
            if result.returncode != 0:
                detail = result.stderr.strip() or f"exit status {result.returncode}"
                raise ValueError(f"could not rename {old} to {new}: {detail}")
        log.info("renamed %s to %s", old, new)


def missing_interfaces(names):
    """Return the names that don't match an interface in this container.

    Args:
        names: Interface names given on the command line.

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


def main(argv=None):
    """Parse arguments, validate the rules, then start the relay.

    Args:
        argv: Command-line arguments without the program name. Defaults to
            sys.argv[1:] when None.

    Raises:
        SystemExit: On bad arguments, an unsupported platform, or an invalid
            rule file. The exit status is nonzero in each case.
    """
    parser = argparse.ArgumentParser(prog="mdns-mirror")
    parser.add_argument("--rules", required=True, help="path to the rules YAML file")
    parser.add_argument("-v", "--verbose", action="store_true", help="log every mirror decision")
    parser.add_argument(
        "networks",
        nargs="+",
        help="container interface names to mirror between, or OLD=NEW to rename an interface",
    )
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
        names, renames = parse_networks(args.networks)
        with open(args.rules) as f:
            rules = load_rules(f.read())
        check_networks(rules, names)
    except (OSError, ValueError) as error:
        parser.exit(1, f"mdns-mirror: {error}\n")

    try:
        rename_interfaces(renames)
    except ValueError as error:
        parser.exit(1, f"mdns-mirror: {error}\n")

    absent = missing_interfaces(names)
    if absent:
        parser.exit(
            1,
            f"mdns-mirror: no network interface named {', '.join(absent)} in this container. "
            "Check the container's network attachments and the interface names in the command.\n",
        )

    log.info("mirroring mDNS between %s with %d rules", ", ".join(names), len(rules))
    run(rules, names)


if __name__ == "__main__":
    main()
