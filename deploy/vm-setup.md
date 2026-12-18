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

Only `personal` has an address, which is the VM's management IP. The `iot` and `nas` VLANs have no address, so the VM can't route to them. Setting `link-local: []` removes the automatic IPv6 link-local addresses from every interface.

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

```sh
docker network create -d macvlan --subnet 192.168.10.0/24 -o parent=personal personal_net
docker network create -d macvlan --subnet 192.168.20.0/24 -o parent=iot iot_net
docker network create -d macvlan --subnet 192.168.30.0/24 -o parent=nas nas_net
```

The `-o parent=` value is the VLAN interface name from step 1.

## 5. Compose file

Create `compose.yaml` next to your rules file. Each network is an external network created in step 4:

```yaml
services:
  mdns-mirror:
    image: ghcr.io/davidvaleri/mdns-mirror:latest
    restart: unless-stopped
    cap_add:
      - NET_ADMIN
    command: ["--rules", "/etc/mdns-mirror/rules.yaml", "eth0=personal", "eth1=iot", "eth2=nas"]
    volumes:
      - ./rules.yaml:/etc/mdns-mirror/rules.yaml:ro
    networks:
      - personal
      - iot
      - nas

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

The `command` lists the container's networks after the rules path. Docker names the interfaces `eth0`, `eth1`, and so on, in an order you should confirm. Each `OLD=NEW` argument renames the interface `OLD` to `NEW` when the container starts, so the rules can use readable names such as `personal`. `NEW` must be 1 to 15 letters, digits, hyphens, or underscores. Run `docker compose exec mdns-mirror ip -br link` after starting the container to confirm which `ethN` is which network, and make the `command` match it. Then use the `NEW` names in `rules.yaml`.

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

SSH to the VM at `192.168.10.5` to confirm management access still works.

## Logging

By default the container logs startup messages and errors. To log every mirror decision, add `--verbose` to the `command` list. Each decision line shows the source network, output network, message kind, delivery type, and whether the message was relayed or dropped.

## Known limitation

The VM can't reach the container over the same VLAN. This is how macvlan works. You can still SSH into the VM, and you can reach the container's mirrored networks from other hosts. If you later need the VM to talk to the container directly, add a macvlan shim on the `personal` VLAN.
