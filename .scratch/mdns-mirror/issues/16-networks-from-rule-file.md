# 16: Take the mirror's networks from the rule file

**What to build:** The networks the mirror relays between are the networks the rule file names. Each network is a container interface named in the Compose file with `interface_name`, so the network list is written once and the rules read as network names. The mirror stops at startup if a named network has no container interface, or if the rule file names no networks. See story 50 and ADR-0006.

**Blocked by:** None (can start immediately)

**Status:** done

- [x] The mirror relays between the networks the rules name, in the order they first appear
- [x] A rule file that names no networks stops the container with an error
- [x] A network named in a rule with no matching container interface stops the container and names the missing interface
- [x] The Compose example in the setup guide names each network's container interface with `interface_name`
- [x] The spec, glossary, and ADR-0006 describe names set by Compose, not by the mirror
