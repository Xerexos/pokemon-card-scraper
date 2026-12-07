#!/usr/bin/env bash
# Run inside the container/VM, from anywhere. Sets up config files and starts the bot.
# Safe to run again: it keeps your existing .env, config.yaml and data.
set -euo pipefail
cd "$(dirname "$0")/.."

command -v docker >/dev/null || { echo "Docker isn't installed. On Debian: curl -fsSL https://get.docker.com | sh"; exit 1; }

[ -f config.yaml ] || { cp config.example.yaml config.yaml; echo "Created config.yaml"; }
if [ ! -f .env ]; then
  cp .env.example .env
  PASS="$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 16)"
  TOPIC="card-bot-$(tr -dc 'a-z0-9' </dev/urandom | head -c 12)"
  sed -i "s/^WEB_PASSWORD=.*/WEB_PASSWORD=$PASS/; s/^NTFY_TOPIC=.*/NTFY_TOPIC=$TOPIC/" .env
  chmod 600 .env
  echo "Created .env with a phone-app password and a private ntfy topic."
fi
mkdir -p data && chown 1000:1000 data   # the bot runs as user 1000 in Docker

docker compose up -d --build

IP="$(hostname -I | awk '{print $1}')"
PASS="$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)"
TOPIC="$(grep '^NTFY_TOPIC=' .env | cut -d= -f2-)"
cat <<DONE

Card Bot is running.

  Phone app:  http://$IP:8080
  Password:   $PASS
  Alerts:     install the "ntfy" app and subscribe to the topic: $TOPIC

Add your keys (eBay, Best Buy, email) to $(pwd)/.env, then: docker compose up -d
Logs: docker compose logs -f
DONE
if command -v tailscale >/dev/null && tailscale ip -4 >/dev/null 2>&1; then
  echo "  Away from home (Tailscale): http://$(tailscale ip -4 | head -1):8080"
fi
