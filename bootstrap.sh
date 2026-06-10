#!/usr/bin/env bash
# WinnyWoo Hermes — OVH bootstrap.
#
# Usage (run on the OVH host as a user with sudo):
#   cd /opt/winnywoo
#   bash deploy/ovh/bootstrap.sh
#
# Assumes:
#   * Docker + docker compose installed (verified on 57.130.58.222 ✓)
#   * Source synced into /opt/winnywoo via rsync from your laptop
#   * /opt/winnywoo/deploy/ovh/.env populated from .env.example

set -euo pipefail

cd "$(dirname "$0")/../.."   # repo root: /opt/winnywoo

REPO_ROOT="$(pwd)"
DEPLOY_DIR="$REPO_ROOT/deploy/ovh"

echo "=== 1. open firewall ports 80 + 443 ==="
sudo ufw allow 80/tcp comment 'caddy http (le challenge)' || true
sudo ufw allow 443/tcp comment 'caddy https'              || true
sudo ufw allow 443/udp comment 'caddy http3'              || true
sudo ufw status numbered | head -15

echo ""
echo "=== 2. check .env exists ==="
if [ ! -f "$DEPLOY_DIR/.env" ]; then
    echo "ERROR: $DEPLOY_DIR/.env not found"
    echo "Copy .env.example to .env and populate the secrets first."
    exit 1
fi
echo "  .env present"

echo ""
echo "=== 3. build & start ==="
cd "$DEPLOY_DIR"
docker compose --env-file .env build hermes
docker compose --env-file .env up -d

echo ""
echo "=== 4. wait for healthy ==="
for i in {1..30}; do
    if docker inspect --format='{{.State.Health.Status}}' winnywoo-hermes 2>/dev/null | grep -q healthy; then
        echo "  hermes container healthy ✓"
        break
    fi
    sleep 5
done

echo ""
echo "=== 5. status ==="
docker compose ps
echo ""
echo "Caddy will request a Let's Encrypt cert for"
echo "  hermes-57-130-58-222.nip.io"
echo "on first HTTPS hit. Check progress:"
echo "  docker logs winnywoo-caddy | tail -30"
echo ""
echo "Smoke-test the gateway proxy:"
echo "  curl -fsS \"https://hermes-57-130-58-222.nip.io/health\""
