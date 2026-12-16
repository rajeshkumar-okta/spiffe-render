#!/bin/sh
# Starts SPIRE server in the background, waits until healthy, then runs the broker in the foreground.
set -eu
: "${TRUST_DOMAIN:?TRUST_DOMAIN must be set}"
export PARENT_ID="${PARENT_ID:-spiffe://$TRUST_DOMAIN/broker}"
mkdir -p /var/lib/spire/server /var/lib/spire/logs /tmp/spire-server/private

spire-server run -config /etc/spire/server/server.conf -expandEnv &
SPIRE_PID=$!

i=0
until spire-server healthcheck -socketPath "$SPIRE_SERVER_SOCKET" >/dev/null 2>&1; do
  i=$((i+1)); [ "$i" -gt 60 ] && { echo "spire-server did not become healthy"; exit 1; }
  kill -0 "$SPIRE_PID" 2>/dev/null || { echo "spire-server exited"; exit 1; }
  sleep 1
done
echo "spire-server healthy (trust domain $TRUST_DOMAIN)"

# If the broker stops, stop SPIRE too so Render restarts the whole container.
trap 'kill "$SPIRE_PID" 2>/dev/null' EXIT
python3 /app/svid_broker.py
