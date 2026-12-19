"""Command-line entry point: python -m mdns_mirror.

Usage:
    python -m mdns_mirror [--rules RULES.yaml] [--verbose]

The rules default to DEFAULT_RULES, the path the container image mounts them
at. The networks are the networks the rule file names, and each must be a
container interface. Validates the rule file first. If it's invalid, names
no networks, or names a network with no container interface, the program
exits before relaying anything.
"""

import argparse
import logging
import socket
import sys

from mdns_mirror.relay import run
from mdns_mirror.rules import load_rules, network_names

log = logging.getLogger("mdns_mirror")

DEFAULT_RULES = "/etc/mdns-mirror/rules.yaml"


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

    log.info("mirroring mDNS between %s with %d rules", ", ".join(names), len(rules))
    run(rules, names)


if __name__ == "__main__":
    main()
