#!/bin/sh
# MediDesk health check: containers, API through Caddy (HTTPS), outbound internet (egress),
# backups, WAL archiving, disk space, TLS certificate / CA expiry.
# Exit code 0 = OK, 1 = something needs attention.
. "$(dirname "$0")/_common.sh"
require_env_file
problems=0
problem() { echo "PROBLEM: $*"; problems=$((problems + 1)); }

echo "== Containers"
for s in db api web backup; do
  state=$(dc ps --format '{{.State}} {{.Health}}' "$s" 2>/dev/null || true)
  if [ "$state" = "running healthy" ]; then echo "ok      $s"; else problem "$s is '${state:-not running}'"; fi
done
# One-shot: must have finished with exit code 0 (last "up -d").
state=$(migrate_state)
if [ "$state" = "exited 0" ]; then echo "ok      migrate (one-shot, exited 0)"
else problem "migrate is '${state:-missing}' (expected 'exited 0'; check: compose.sh logs migrate)"; fi

echo "== API through Caddy (HTTPS)"
site=$(first_site)
port=$(env_value MEDIDESK_HTTPS_PORT); port=${port:-443}
# -k: reachability only (certificate validity is checked below). The status code is the last word.
code=$(curl -sk --max-time 10 -w ' %{http_code}' \
  --resolve "$site:$port:127.0.0.1" "https://$site:$port/api/v1/health/ready" 2>/dev/null | awk 'END {print $NF}')
code=${code:-000}
if [ "$code" = 200 ]; then echo "ok      https://$site:$port/api/v1/health/ready -> 200"
else problem "https://$site:$port/api/v1/health/ready returned $code"; fi

echo "== Outbound internet (API)"
# The API must never have a direct route out. With the "egress" profile it reaches only the
# allow-listed hosts through egress-proxy (docs/deployment.md, "Outbound internet").
probe() { dc exec -T api python - "$@" < "$DEPLOY_DIR/scripts/container/egress-probe.py" 2>/dev/null | tr -d '\r'; }
# Is $1 covered by the allow-list $2 (exact name, or a ".domain" entry)?
host_allowed() {
  for h in $(printf '%s' "$2" | tr ',;' '  '); do
    case "$h" in
      "$1") return 0 ;;
      .*) case "$1" in *"$h" | "${h#.}") return 0 ;; esac ;;
    esac
  done
  return 1
}
url_host() { printf '%s' "$1" | sed -e 's#^[a-zA-Z]*://##' -e 's#[/:?].*$##' | tr 'A-Z' 'a-z'; }
profiles=$(env_value COMPOSE_PROFILES | tr -d ' ')
case ",$profiles," in *,egress,*) egress=on ;; *) egress=off ;; esac
allowed=$(env_value EGRESS_ALLOWED_HOSTS | tr 'A-Z' 'a-z'); allowed=${allowed:-bedrock-runtime.ap-south-1.amazonaws.com}
ai=$(env_value AI_PROVIDER); ai=${ai:-disabled}
stt_url=$(env_value STT_BASE_URL)
out=$(probe direct) && rc=0 || rc=$?
case $rc in
  0) echo "ok      no direct route from the API to the internet ($out)" ;;
  1) problem "the API can reach the internet directly ($out) - the api service must be on internal networks only" ;;
  *) problem "direct egress test did not run (${out:-no output})" ;;
esac
if [ "$egress" = off ]; then
  echo "info    egress OFF (COMPOSE_PROFILES has no 'egress'): the API cannot reach any outside service"
  state=$(dc --profile egress ps -a --format '{{.State}}' egress-proxy 2>/dev/null || true)
  [ -z "$state" ] || problem "egress-proxy still exists although egress is off - remove it: compose.sh --profile egress rm -sf egress-proxy"
  [ "$ai" = disabled ] || problem "AI_PROVIDER=$ai needs the egress profile; until then every AI draft falls back to the Basic Draft"
  case "$stt_url" in https://*) problem "STT_BASE_URL is a remote engine ($(url_host "$stt_url")) but the egress profile is off" ;; esac
else
  echo "info    egress ON through egress-proxy; allowed hosts: $allowed"
  state=$(dc ps --format '{{.State}} {{.Health}}' egress-proxy 2>/dev/null || true)
  if [ "$state" = "running healthy" ]; then echo "ok      egress-proxy"; else problem "egress-proxy is '${state:-not running}'"; fi
  out=$(probe refused example.com) && rc=0 || rc=$?
  case $rc in
    0) echo "ok      egress-proxy refuses hosts that are not allow-listed (example.com: $out)" ;;
    1) problem "egress-proxy did NOT refuse example.com ($out) - check EGRESS_ALLOWED_HOSTS" ;;
    *) problem "egress-proxy could not be tested (${out:-no output})" ;;
  esac
  first=$(for h in $(printf '%s' "$allowed" | tr ',;' '  '); do case "$h" in .*) ;; *) echo "$h"; break ;; esac; done)
  if [ -n "$first" ]; then
    out=$(probe allowed "$first") && rc=0 || rc=$?
    if [ "$rc" = 0 ]; then echo "ok      egress-proxy reaches $first:443"
    else problem "egress-proxy cannot reach $first:443 (${out:-no output}) - internet link, DNS or hospital firewall"; fi
  fi
  if [ "$ai" = anthropic_bedrock ]; then
    region=$(env_value AWS_REGION); region=${region:-ap-south-1}
    host_allowed "bedrock-runtime.$region.amazonaws.com" "$allowed" \
      || problem "AI_PROVIDER=anthropic_bedrock: add bedrock-runtime.$region.amazonaws.com to EGRESS_ALLOWED_HOSTS"
  fi
  case "$stt_url" in
    https://*) host_allowed "$(url_host "$stt_url")" "$allowed" \
      || problem "STT_BASE_URL host $(url_host "$stt_url") is not in EGRESS_ALLOWED_HOSTS" ;;
  esac
fi

echo "== Backups"
dc exec -T backup sh /opt/medidesk/backup.sh status || problem "backup status unavailable"
dc exec -T backup sh /opt/medidesk/backup.sh healthcheck || problem "no successful dump in the last 26 hours"
archiver=$(dc exec -T db psql -X -A -t -U postgres -d postgres -c \
  "SELECT CASE WHEN last_failed_time IS NOT NULL AND (last_archived_time IS NULL OR last_failed_time > last_archived_time) THEN 'failing' ELSE 'ok' END FROM pg_stat_archiver" 2>/dev/null | tr -d '\r')
if [ "$archiver" = ok ]; then echo "ok      WAL archiving"
else problem "WAL archiving is failing (point-in-time recovery at risk; pg_wal may fill the disk)"; fi

echo "== Database logins (least privilege)"
# The runtime login must own nothing (an owner could ALTER tables or disable the append-only
# audit trigger), have no CREATE/TRUNCATE, data rights on every table and only SELECT on
# alembic_version (so it cannot fake the schema version).
if db_roles verify; then echo "ok      runtime login '$(db_runtime)' cannot alter tables, disable triggers or write alembic_version"
else problem "database logins/grants are not least-privilege (see FAIL lines; run upgrade-db-roles.sh)"; fi
# Only the one-shot migrate service may hold the schema owner login, never the API container.
# (The environment is compared here, never printed.)
api_env=$(dc exec -T api env 2>/dev/null | tr -d '\r' || true)
owner_pw=$(env_value POSTGRES_OWNER_PASSWORD)
if [ -z "$api_env" ]; then
  problem "could not read the API container's environment"
else
  leak=""
  case "$api_env" in *MIGRATION_DATABASE_URL=*) leak="MIGRATION_DATABASE_URL" ;; esac
  case "$api_env" in *"://$(db_owner):"*) leak="$leak schema-owner-URL" ;; esac
  if [ -n "$owner_pw" ]; then case "$api_env" in *"$owner_pw"*) leak="$leak owner-password" ;; esac; fi
  if [ -z "$leak" ]; then echo "ok      API container has no schema owner login (only the migrate service has it)"
  else problem "API container holds the schema owner login ($leak) - use this release's docker-compose.prod.yml and run compose.sh up -d"; fi
fi

echo "== Disk space (database volume)"
dc exec -T db df -h /var/lib/postgresql | tail -n 1
used=$(dc exec -T db df -P /var/lib/postgresql | awk 'NR==2 {gsub("%","",$5); print $5}' | tr -d '\r')
[ "${used:-0}" -lt 85 ] || problem "database disk is ${used}% full"

echo "== TLS certificates"
mode=$(env_value MEDIDESK_TLS_MODE); mode=${mode:-internal}
# $1 = path in the web container, $2 = minimum seconds left, $3 = label
check_cert() {
  pem=$(dc exec -T web cat "$1" 2>/dev/null) || { problem "$3: $1 not found"; return 0; }
  info=$(printf '%s\n' "$pem" | dc exec -T backup openssl x509 -noout -enddate 2>/dev/null | tr -d '\r')
  if printf '%s\n' "$pem" | dc exec -T backup openssl x509 -noout -checkend "$2" >/dev/null 2>&1; then
    echo "ok      $3 ($info)"
  else
    problem "$3 expires within $(( $2 / 86400 )) day(s) or is invalid ($info)"
  fi
}
certs() { dc exec -T web find /data/caddy/certificates -name '*.crt' 2>/dev/null | tr -d '\r'; }
case "$mode" in
  internal)
    check_cert /data/caddy/pki/authorities/local/root.crt $((365 * 86400)) "local root CA (re-install on devices before it expires)"
    check_cert /data/caddy/pki/authorities/local/intermediate.crt 3600 "local intermediate CA (auto-renewed)"
    for f in $(certs); do check_cert "$f" 3600 "server certificate $(basename "$f") (auto-renewed)"; done
    ;;
  files)
    check_cert /etc/caddy/certs/fullchain.pem $((21 * 86400)) "hospital/public certificate (replace before expiry)"
    ;;
  acme-dns)
    for f in $(certs); do check_cert "$f" $((10 * 86400)) "ACME certificate $(basename "$f") (auto-renewed)"; done
    ;;
esac

echo
if [ "$problems" -eq 0 ]; then
  echo "ALL CHECKS PASSED"
else
  echo "$problems PROBLEM(S) - see docs/operations.md"
  exit 1
fi
