#!/bin/sh
# MediDesk egress proxy entrypoint: writes the allow-lists from the environment, checks the
# configuration, then runs Squid in the foreground.
#   EGRESS_ALLOWED_HOSTS  host names, comma or space separated. "name" = exactly that host;
#                         ".example.com" = example.com and every sub-domain (avoid for clouds).
#   EGRESS_ALLOWED_PORTS  destination ports for CONNECT (default 443).
set -eu
run=/tmp/squid
mkdir -p "$run"
chmod 0700 "$run"

hosts_file=$run/allowed-hosts
ports_file=$run/allowed-ports
: > "$hosts_file"
: > "$ports_file"

for h in $(printf '%s' "${EGRESS_ALLOWED_HOSTS:-}" | tr ',;' '  '); do
  h=$(printf '%s' "$h" | tr 'A-Z' 'a-z')
  # Host names only (letters, digits, dots, hyphens) with at least two labels: no wildcards,
  # no IP addresses (the last label must start with a letter), no bare ".com".
  if printf '%s' "$h" | grep -Eq '^\.?([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]([a-z0-9-]*[a-z0-9])?$'; then
    echo "$h" >> "$hosts_file"
  else
    echo "medidesk-egress-proxy: ignoring invalid allow-list entry '$h' (host names only)" >&2
  fi
done

for p in $(printf '%s' "${EGRESS_ALLOWED_PORTS:-443}" | tr ',;' '  '); do
  case "$p" in
    ''|*[!0-9]*) echo "medidesk-egress-proxy: ignoring invalid port '$p'" >&2 ;;
    *) if [ "$p" -ge 1 ] && [ "$p" -le 65535 ]; then echo "$p" >> "$ports_file"; fi ;;
  esac
done
[ -s "$ports_file" ] || echo 443 > "$ports_file"

if [ ! -s "$hosts_file" ]; then
  # Squid needs at least one entry; ".invalid" is a reserved name that never resolves.
  echo "medidesk-egress-proxy: EGRESS_ALLOWED_HOSTS is empty - every destination is refused." >&2
  echo ".invalid" > "$hosts_file"
fi

echo "medidesk-egress-proxy: allowed hosts: $(tr '\n' ' ' < "$hosts_file")" >&2
echo "medidesk-egress-proxy: allowed ports: $(tr '\n' ' ' < "$ports_file")" >&2

squid -k parse -f /etc/squid/squid.conf >/dev/null 2>&1 || {
  echo "medidesk-egress-proxy: configuration check failed:" >&2
  squid -k parse -f /etc/squid/squid.conf >&2 || true
  exit 1
}
# -N: foreground, no daemon (messages go to cache_log = stderr).
exec squid -N -f /etc/squid/squid.conf
