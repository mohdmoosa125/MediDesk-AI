# syntax=docker/dockerfile:1.7
#
# MediDesk AI egress proxy: a minimal Squid that lets the API open HTTPS tunnels (CONNECT)
# ONLY to an allow-list of host names (an approved hosted AI endpoint, a remote speech-to-text
# engine). Everything else is refused. It is started only with the compose profile "egress";
# without it the API has no route out of the server at all (docs/deployment.md, "Outbound
# internet"). Squid never sees the content: the API's TLS goes end to end through the tunnel.
#
# Build: normally by deploy/docker-compose.prod.yml (--profile egress).
#   docker build -t medidesk-egress-proxy:<version> deploy/egress-proxy

ARG ALPINE_IMAGE=alpine:3.24.4

FROM ${ALPINE_IMAGE}
# Squid from the pinned Alpine release (Alpine backports security fixes into its stable
# branch; rebuild monthly with the other images). No cache, no helpers, no pinger.
RUN apk add --no-cache squid \
 && rm -rf /var/cache/squid /var/log/squid /etc/squid/*.default /etc/squid/*.documented \
 && squid -v | head -n 1
COPY --chown=root:root --chmod=0644 squid.conf /etc/squid/squid.conf
COPY --chown=root:root --chmod=0755 entrypoint.sh /usr/local/bin/medidesk-egress-proxy
# Unprivileged (the "squid" user of the package); compose adds read-only root, no capabilities,
# no-new-privileges. Runtime files (allow-lists, pid) live in /tmp (tmpfs).
USER squid:squid
EXPOSE 3128
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["squid", "-k", "check", "-f", "/etc/squid/squid.conf"]
ENTRYPOINT ["/usr/local/bin/medidesk-egress-proxy"]
