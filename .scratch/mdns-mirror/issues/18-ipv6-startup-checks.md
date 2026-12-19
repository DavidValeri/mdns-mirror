# 18: IPv6 startup checks and DAD wait

**What to build:** Startup checks which families each network has: IPv4 from the interface's address, and link-local IPv6 from `/proc/net/if_inet6`. A network with neither family stops startup, naming it. A network with one family is relayed over that family only, and startup logs which family is off. For each network with IPv6, startup waits, with a timeout, until its link-local address is no longer tentative. A failed duplicate address detection or a timeout stops startup, naming the network. The relay opens sockets only for the families each network has, and a message is only offered to networks with a socket for its family.

**Blocked by:** None

**Status:** done

- [x] A network with neither IPv4 nor link-local IPv6 stops startup with an error that names it
- [x] A network with only IPv4 starts, and the startup log says IPv6 is off for it
- [x] A network with only IPv6 starts, and the startup log says IPv4 is off for it
- [x] Startup waits until each IPv6 network's link-local address is non-tentative
- [x] A failed duplicate address detection, or a timeout, stops startup with an error that names the network
- [x] A message is never offered to a network with no socket for its family
- [x] The flag bit values (tentative 0x40, DAD failed 0x08, link-local scope 0x20) are confirmed on the VM. On `mdns-mirror` (kernel 7.0.0), a new VLAN link-local address showed `c0` (tentative, scope `20`) for about 2 seconds, then `80`. A duplicate address on an isolated bridge showed `c8` (DAD failed, still tentative).
- [x] Namespace test: a network with IPv6 disabled (`net.ipv6.conf.<dev>.disable_ipv6=1`) starts IPv4-only and logs it
- [x] Namespace test: a network with neither family fails startup
- [x] Namespace test: startup waits for a tentative address to settle
- [x] The three tests carry `covers` markers for `mdns-mirror:story:52` or `mdns-mirror:story:53` as appropriate
