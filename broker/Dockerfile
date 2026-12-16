# SPIRE server + SVID broker in ONE container (Render services can't share a socket/volume).
# Build context is the repo root: docker build -f broker/Dockerfile .
ARG SPIRE_VERSION=1.11.1
FROM ghcr.io/spiffe/spire-server:${SPIRE_VERSION} AS spire

FROM python:3.12-slim
COPY --from=spire /opt/spire/bin/spire-server /usr/local/bin/spire-server
COPY spire/server/server.conf /etc/spire/server/server.conf
COPY broker/svid_broker.py broker/start.sh scripts/spire.sh /app/
RUN chmod 0755 /app/start.sh && chmod 0644 /app/svid_broker.py
ENV SPIRE_SERVER_BIN=/usr/local/bin/spire-server \
    SPIRE_SERVER_SOCKET=/tmp/spire-server/private/api.sock \
    AUDIT_LOG=/var/lib/spire/logs/audit.log \
    PYTHONUNBUFFERED=1
EXPOSE 10000
CMD ["/app/start.sh"]
