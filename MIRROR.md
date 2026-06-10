# winnywoo-runtime

Mirror of the OVH host's WinnyWoo runtime stack — exactly what's running on
`57.130.58.222` under `/opt/winnywoo/deploy/ovh/`.

## What this is

The OVH host runs three containers behind Caddy + Let's Encrypt:

- `winnywoo-hermes-web` — the React dashboard SPA served from the FastAPI
  `hermes-web` process (same image, port 8080).
- `winnywoo-hermes-shim` — the FastAPI shim (`hermes_server.py`) that bridges
  the Railway gateway's chat path to the local Hermes runtime.
- `winnywoo-caddy` — reverse proxy + TLS at `hermes-57-130-58-222.nip.io`.

This repo holds **everything needed to rebuild that stack from scratch on
a fresh host**: the `Dockerfile.hermes` build context, `docker-compose.yml`,
`Caddyfile`, the `hermes_server.py` shim, the `bootstrap-hermes.sh` host
provisioner, and the `hermes-defaults/` runtime config.

## What's NOT in this repo (intentionally)

- `.env` — live secrets (HF_TOKEN, HERMES_PROXY_SECRET, Supabase keys).
  Stays only on the host. See `.env.example` for the schema.
- Hermes-agent source code — pulled from the vendored fork at build time.
  See `Dockerfile.hermes` for the exact path.
- Docker volume contents (audit DB, approval store, Let's Encrypt certs) —
  those live in `/var/lib/docker/volumes/ovh_*` on the host.

## Restore

```bash
# 1. Pick a fresh Ubuntu host
# 2. Drop this folder under /opt/winnywoo/deploy/ovh
# 3. cp .env.example .env  →  fill in the secrets
# 4. sudo ./bootstrap-hermes.sh
```

## Source

Pulled from `ubuntu@57.130.58.222:/opt/winnywoo/deploy/ovh/` on 2026-06-10.

Master spec for the WinnyWoo platform: see the
`jobboat-fr/WinnyWoo` repo (`SPECS.md`, `VIGIL_INTEGRATION_SPEC.md`).
