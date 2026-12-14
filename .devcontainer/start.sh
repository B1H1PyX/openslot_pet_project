#!/usr/bin/env bash
# Start the demo server in the background each time the codespace is opened.
set -euo pipefail
cd "$(dirname "$0")/../backend"

if [ -n "${CODESPACE_NAME:-}" ]; then
  # Links in e-mails, QR codes and the bot use the forwarded https address.
  export BASE_URL="https://${CODESPACE_NAME}-8000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN}"
fi

if ! curl -fs http://127.0.0.1:8000/health >/dev/null 2>&1; then
  nohup python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers \
    --forwarded-allow-ips='*' > /tmp/openslot.log 2>&1 &
fi
echo "OpenSlot: open the forwarded port 8000. Demo login is in README.md."
