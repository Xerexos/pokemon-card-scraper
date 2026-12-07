#!/usr/bin/env bash
# Run this on the Proxmox host (Shell in the web UI, or SSH as root).
# Creates a small Debian 12 container with Docker and git, ready for the bot.
#
#   bash create-lxc.sh                 # next free ID, storage local-lvm, bridge vmbr0
#   CTID=150 STORAGE=local-zfs TAILSCALE=1 bash create-lxc.sh
set -euo pipefail

CTID="${CTID:-$(pvesh get /cluster/nextid)}"
HOSTNAME="${HOSTNAME_CT:-card-bot}"
STORAGE="${STORAGE:-local-lvm}"
TEMPLATE_STORAGE="${TEMPLATE_STORAGE:-local}"
BRIDGE="${BRIDGE:-vmbr0}"
DISK_GB="${DISK_GB:-8}"
MEMORY_MB="${MEMORY_MB:-1024}"
CORES="${CORES:-1}"
TAILSCALE="${TAILSCALE:-0}"   # 1 = allow Tailscale inside, for phone access away from home

command -v pct >/dev/null || { echo "Run this on the Proxmox host."; exit 1; }

echo "Finding the Debian 12 template..."
pveam update >/dev/null
TEMPLATE="$(pveam available --section system | awk '/debian-12-standard/ {print $2}' | sort -V | tail -1)"
[ -n "$TEMPLATE" ] || { echo "No Debian 12 template found."; exit 1; }
if ! pveam list "$TEMPLATE_STORAGE" | grep -q "$TEMPLATE"; then
  pveam download "$TEMPLATE_STORAGE" "$TEMPLATE"
fi

echo "Creating container $CTID ($HOSTNAME)..."
pct create "$CTID" "$TEMPLATE_STORAGE:vztmpl/$TEMPLATE" \
  --hostname "$HOSTNAME" --cores "$CORES" --memory "$MEMORY_MB" --swap 512 \
  --rootfs "$STORAGE:$DISK_GB" --net0 "name=eth0,bridge=$BRIDGE,ip=dhcp" \
  --unprivileged 1 --features nesting=1,keyctl=1 --onboot 1 --start 0

if [ "$TAILSCALE" = "1" ]; then
  cat >> "/etc/pve/lxc/$CTID.conf" <<'CONF'
lxc.cgroup2.devices.allow: c 10:200 rwm
lxc.mount.entry: /dev/net/tun dev/net/tun none bind,create=file
CONF
fi

pct start "$CTID"
echo "Waiting for the network..."
for _ in $(seq 1 30); do pct exec "$CTID" -- getent hosts deb.debian.org >/dev/null 2>&1 && break; sleep 2; done

echo "Installing Docker and git inside the container..."
pct exec "$CTID" -- bash -c "apt-get update -qq && apt-get install -y -qq curl git ca-certificates >/dev/null && curl -fsSL https://get.docker.com | sh >/dev/null"
if [ "$TAILSCALE" = "1" ]; then
  pct exec "$CTID" -- bash -c "curl -fsSL https://tailscale.com/install.sh | sh >/dev/null"
fi

IP="$(pct exec "$CTID" -- hostname -I | awk '{print $1}')"
cat <<DONE

Container $CTID is ready at $IP.
Next:
  pct enter $CTID
  git clone https://github.com/Xerexos/pokemon-card-scraper.git /opt/card-bot
  bash /opt/card-bot/deploy/install.sh
DONE
[ "$TAILSCALE" = "1" ] && echo "  tailscale up     # then sign in with the link it prints"
