# 19: VM setup guide creates IPv6-enabled networks

**What to build:** The setup guide creates each macvlan network with IPv6 enabled (`--ipv6`), so the container gets a link-local IPv6 address on each network. It checks the result inside the container with `ip -6 addr`. The VLAN subinterfaces keep `link-local: []`, so the VM host has no IPv6 link-local addresses. Documentation only.

**Blocked by:** None

**Status:** done

- [x] Each `docker network create -d macvlan` command includes `--ipv6`, with no IPv6 subnet required
- [x] A step checks each network's IPv6 link-local address inside the container with `ip -6 addr`
- [x] The guide says IPv6 is optional, and what the mirror logs when a network has none
- [x] The VLAN subinterface steps still set `link-local: []`
