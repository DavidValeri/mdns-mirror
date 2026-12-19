# 17: Read rules from the mounted path by default

**What to build:** The container reads its rules from the path where the image expects the rule file to be mounted, so the Compose file only mounts the file and passes no command. Passing a different path still works. Adding `--verbose` is still done with a command. See story 51.

**Blocked by:** 16

**Status:** done

- [x] With no arguments, the container reads `/etc/mdns-mirror/rules.yaml`
- [x] The setup guide's Compose example has no command, and shows `command` only for `--verbose`
- [x] The image smoke test runs the container without a path argument
