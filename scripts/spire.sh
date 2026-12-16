#!/bin/sh
# Run inside the Render Shell of svid-broker-render:   sh /app/spire.sh entry show
# (Render dashboard -> svid-broker-render -> Shell). Locally: docker exec -it svid-broker sh /app/spire.sh ...
exec spire-server "$@" -socketPath "${SPIRE_SERVER_SOCKET:-/tmp/spire-server/private/api.sock}"
