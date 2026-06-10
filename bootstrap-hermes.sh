#!/bin/sh
# WinnyWoo Hermes bootstrap — runs as the container ENTRYPOINT.
#
# Why this exists
# ───────────────
# /root/.hermes is a NAMED VOLUME (declared in docker-compose.yml as
# `hermes_data`). On first creation, Docker pre-populates the volume from
# whatever the image has at that path. On subsequent starts, the volume's
# content takes precedence over the image — so a stale empty config.yaml
# on the volume would mask the baseline we baked into the image.
#
# This script runs on every container start and is idempotent:
#   * If config.yaml is missing OR has `model: ''`, install the baseline
#     (model + providers + 4 mcp_servers, all enabled).
#   * If cron/jobs.json is missing, install the baseline scheduled jobs
#     (daily-scan at 09:30 weekday).
#   * Otherwise, leave the operator's edits alone.
#
# Then exec's whatever CMD the container was supposed to run.

set -e

DEFAULTS_DIR="/app/defaults/hermes"
HERMES_HOME="/root/.hermes"

# 1) ── config.yaml ────────────────────────────────────────────────────
if [ ! -s "$HERMES_HOME/config.yaml" ]; then
    echo "[bootstrap] no config.yaml on volume → installing WinnyWoo baseline"
    mkdir -p "$HERMES_HOME"
    cp "$DEFAULTS_DIR/config.yaml" "$HERMES_HOME/config.yaml"
elif python3 -c "
import sys, yaml
cfg = yaml.safe_load(open('$HERMES_HOME/config.yaml')) or {}
sys.exit(0 if not cfg.get('model') else 1)
" 2>/dev/null; then
    echo "[bootstrap] config.yaml present but model is empty → re-installing WinnyWoo baseline"
    cp "$DEFAULTS_DIR/config.yaml" "$HERMES_HOME/config.yaml"
else
    echo "[bootstrap] config.yaml has a model set → preserving operator config"
fi

# 2) ── cron jobs.json ─────────────────────────────────────────────────
if [ ! -s "$HERMES_HOME/cron/jobs.json" ]; then
    echo "[bootstrap] no cron/jobs.json → installing baseline (winny:daily-scan)"
    mkdir -p "$HERMES_HOME/cron"
    cp "$DEFAULTS_DIR/cron/jobs.json" "$HERMES_HOME/cron/jobs.json"
else
    echo "[bootstrap] cron/jobs.json present → preserving operator schedule"
fi

# 3) ── exec the actual command ────────────────────────────────────────
exec "$@"
