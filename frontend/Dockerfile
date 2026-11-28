# syntax=docker/dockerfile:1.7
#
# MediDesk AI web image: the static React build served by Caddy, which also terminates TLS
# and reverse-proxies /api/* to the API container (same origin, as the app expects).
# The Caddyfile is NOT baked in; deploy/docker-compose.prod.yml mounts deploy/Caddyfile.
#
# Build:  docker build -t medidesk-web:<version> frontend
# With an ACME DNS-01 plugin (real domain + DNS provider API token, see docs/deployment.md):
#   docker build --build-arg CADDY_FLAVOR=dns \
#     --build-arg CADDY_DNS_MODULE=github.com/caddy-dns/cloudflare -t medidesk-web:<version> frontend

ARG NODE_IMAGE=node:24-slim
# Exact Caddy patch release (runtime "-alpine" image and the matching "-builder-alpine" image
# for the DNS flavour). 2.11.9 (2026-11-05) is the current maintained release: 2.10.x gets no
# fixes, and 2.11.0-2.11.9 fix CVEs/advisories that touch features this config uses (path and
# file matchers, request_body limits, reverse_proxy hop-by-hop headers, the admin API, the
# Go runtime). Check monthly (docs/operations.md) and move to each new 2.11.x / 2.12.x patch.
ARG CADDY_VERSION=2.11.9
# "stock" = official Caddy (tls internal / certificate files); "dns" = Caddy + a DNS plugin.
ARG CADDY_FLAVOR=stock

# ---------------------------------------------------------------- build stage
FROM ${NODE_IMAGE} AS build
WORKDIR /src
ENV npm_config_fund=false \
    npm_config_audit=false \
    npm_config_update_notifier=false
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY . .
# Type-checks (tsc -b) and builds the static bundle into dist/.
RUN npm run build

# ------------------------------------------------- optional Caddy with DNS plugin
FROM caddy:${CADDY_VERSION}-builder-alpine AS caddy-dns-build
ARG CADDY_DNS_MODULE=github.com/caddy-dns/cloudflare
RUN xcaddy build --with ${CADDY_DNS_MODULE}

FROM caddy:${CADDY_VERSION}-alpine AS caddy-stock

FROM caddy:${CADDY_VERSION}-alpine AS caddy-dns
COPY --from=caddy-dns-build /usr/bin/caddy /usr/bin/caddy

# -------------------------------------------------------------- runtime stage
FROM caddy-${CADDY_FLAVOR} AS runtime
# Runs unprivileged on high ports (8080/8443; compose maps 80/443 to them), so the binary
# needs no file capabilities: copying it drops them, which also lets the container run with
# no-new-privileges and every capability dropped.
RUN cp /usr/bin/caddy /usr/bin/caddy.tmp && mv /usr/bin/caddy.tmp /usr/bin/caddy \
 && addgroup -S -g 10002 medidesk-web \
 && adduser -S -D -H -u 10002 -G medidesk-web -s /sbin/nologin medidesk-web \
 && mkdir -p /data/caddy /config/caddy \
 && chown -R medidesk-web:medidesk-web /data /config
COPY --from=build --chown=root:root /src/dist /srv
USER medidesk-web:medidesk-web
EXPOSE 8080 8443
# deploy/Caddyfile serves "ok" on 127.0.0.1:8081 inside the container only.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8081/ || exit 1
