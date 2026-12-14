#!/usr/bin/env bash
# One-time Codespaces setup: dependencies, React build, local .env and demo data.
set -euo pipefail
cd "$(dirname "$0")/.."

python -m pip install -q -r backend/requirements.txt
(cd frontend && npm ci --no-audit --no-fund && npm run build)

if [ ! -f .env ]; then
  cp .env.example .env
  # Fresh random key per codespace; the demo runs with DEBUG=true and SQLite.
  key="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
  sed -i "s|^SECRET_KEY=.*|SECRET_KEY=${key}|" .env
  sed -i "s|^EMBED_BOT_POLLING=.*|EMBED_BOT_POLLING=false|" .env
  grep -q '^EMBED_BOT_POLLING=' .env || echo 'EMBED_BOT_POLLING=false' >> .env
fi

(cd backend && python ../scripts/seed_demo.py)
