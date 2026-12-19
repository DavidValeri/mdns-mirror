# VM setup for the mDNS mirror

This guide sets up an Ubuntu VM to run the mDNS mirror container. The VM keeps one IP address for management, and each mirrored network gets its own macvlan interface inside the container.

The examples use these names and VLAN IDs. Replace them with your own:

| Network  | VLAN ID | Subnet          | VM address             |
| -------- | ------- | --------------- | ---------------------- |
| personal | 10      | 192.168.10.0/24 | 192.168.10.5 (management) |
| iot      | 20      | 192.168.20.0/24 | none                   |
| nas      | 30      | 192.168.30.0/24 | none                   |

The trunk NIC is `enp3s0`. Find yours with `ip -br link`.

## 1. Configure the trunk NIC and VLANs

Create `/etc/netplan/01-mdns-mirror.yaml`:

```yaml
network:
  version: 2
  ethernets:
    enp3s0:
      dhcp4: false
      dhcp6: false
      link-local: []
  vlans:
    personal:
      id: 10
      link: enp3s0
      addresses: [192.168.10.5/24]
      routes:
        - to: default
          via: 192.168.10.1
      nameservers:
        addresses: [192.168.10.1]
      link-local: []
    iot:
      id: 20
      link: enp3s0
      link-local: []
    nas:
      id: 30
      link: enp3s0
      link-local: []
```

Only `personal` has an address, which is the VM's management IP. The `iot` and `nas` VLANs have no address, so the VM can't route to them. Setting `link-local: []` removes the automatic IPv6 link-local addresses from every VLAN interface, so the VM host stays quiet on IPv6. The containers' macvlan networks are separate interfaces and get their own link-local addresses. Step 6 checks this.

Then apply it:

```sh
sudo chmod 600 /etc/netplan/01-mdns-mirror.yaml
sudo netplan apply
```

## 2. Disable forwarding

Create `/etc/sysctl.d/99-mdns-mirror.conf`:

```
net.ipv4.ip_forward = 0
net.ipv6.conf.all.forwarding = 0
```

Apply it:

```sh
sudo sysctl --system
```

## 3. Install Docker

Install Docker Engine with the Compose plugin from Docker's Ubuntu repository, and make sure it starts on boot:

```sh
sudo systemctl enable --now docker
```

## 4. Create one macvlan network per mirrored network

Each network is a macvlan on its VLAN subinterface. Docker creates the macvlan, and the container gets its own address on it.

Create each network with `--ipv6`. The container needs an IPv6 link-local address on each network to relay IPv6 mDNS, and `--ipv6` provides it. Without `--ipv6`, Docker can leave the container with no IPv6 at all. Global IPv6 addresses aren't needed, so no IPv6 subnet is required.

```sh
docker network create -d macvlan --ipv6 --subnet 192.168.10.0/24 -o parent=personal personal_net
docker network create -d macvlan --ipv6 --subnet 192.168.20.0/24 -o parent=iot iot_net
docker network create -d macvlan --ipv6 --subnet 192.168.30.0/24 -o parent=nas nas_net
```

The `-o parent=` value is the VLAN interface name from step 1. Without an IPv6 subnet, Docker chooses a random unique local prefix for the network. If your site already uses unique local addresses and you want to rule out overlap, add `--subnet` with an IPv6 prefix you choose.

IPv6 is optional per network. A network without IPv6 is relayed over IPv4 only, and the mirror logs which families each network has at startup. Step 6 shows how to check.

## 5. Compose file

Create `compose.yaml` next to your rules file. Each network is an external network created in step 4:

```yaml
services:
  mdns-mirror:
    image: ghcr.io/davidvaleri/mdns-mirror:latest
    restart: unless-stopped
    cap_add:
      - NET_ADMIN
    volumes:
      - ./rules.yaml:/etc/mdns-mirror/rules.yaml:ro
    networks:
      personal:
        interface_name: personal
      iot:
        interface_name: iot
      nas:
        interface_name: nas

networks:
  personal:
    external: true
    name: personal_net
  iot:
    external: true
    name: iot_net
  nas:
    external: true
    name: nas_net
```

`restart: unless-stopped` starts the container whenever Docker starts, so it comes back after a reboot. `cap_add: NET_ADMIN` lets the container load its firewall rules when it starts. The rules drop all traffic except mDNS.

Each `interface_name` sets the name of that network's interface inside the container. The mirror reads the network names from `rules.yaml`, so every name used in a rule must match an `interface_name` here. Interface names are limited to 15 characters, so use a shorter name for any network whose name is longer. Run `docker compose exec mdns-mirror ip -br link` after starting the container to confirm the names.

Before starting, confirm the VLAN interfaces exist on the VM. Run this from the repository on the VM, with the VLAN interface names from step 1:

```sh
deploy/check-vlans.sh enp3s0.10 enp3s0.20 enp3s0.30
```

If any are reported missing, fix the netplan file and run `sudo netplan apply` before continuing.

The `image` line uses `latest`, which points to the newest non-prerelease version. Each release publishes the image for `linux/amd64` and `linux/arm64`, so the same tag works on x86 and ARM VMs. The available tags are listed on the package page at `github.com/DavidValeri/mdns-mirror/pkgs/container/mdns-mirror`. If the package is private, sign in first with `docker login ghcr.io` using a token that can read packages.

Pull the image and start it:

```sh
docker compose pull
docker compose up -d
```

To update, run `docker compose pull` and then `docker compose up -d`. The container restarts on the newest release. To stay on a specific version instead, replace `latest` with a version tag such as `1.2.0`.

## 6. Verify

Check the VM's addresses. Only the management VLAN should have an IP:

```sh
ip -br addr
```

Check forwarding is off:

```sh
sysctl net.ipv4.ip_forward net.ipv6.conf.all.forwarding
```

Both should print `0`.

Check the container has an address on each network:

```sh
docker compose exec mdns-mirror ip -br addr
```

Check each network has an IPv6 link-local address inside the container. Each `fe80::` address should be listed without the `tentative` flag. A tentative address is still being checked for duplicates, and the mirror waits for it at startup:

```sh
docker compose exec mdns-mirror ip -6 addr show scope link
```

The startup log says which families each network has. A network reported as `IPv6 off` is relayed over IPv4 only. If that's not expected, check its macvlan was created with `--ipv6` in step 4:

```sh
docker compose logs mdns-mirror | grep "IPv"
```

SSH to the VM at `192.168.10.5` to confirm management access still works.

## Logging

By default the container logs startup messages and errors. To log every mirror decision, add a `command` with `--verbose` to the service in `compose.yaml`: `command: ["--verbose"]`. The mirror still uses the default rules path. Each decision line shows the source network, output network, message kind, delivery type, and whether the message was relayed or dropped.

## Known limitation

The VM can't reach the container over the same VLAN. This is how macvlan works. You can still SSH into the VM, and you can reach the container's mirrored networks from other hosts. If you later need the VM to talk to the container directly, add a macvlan shim on the `personal` VLAN.
