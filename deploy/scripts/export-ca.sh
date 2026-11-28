#!/bin/sh
# Copy Caddy's local root CA certificate (public, not secret) to deploy/ca-export/ so it
# can be installed on staff PCs, kiosks and managed phones (only for MEDIDESK_TLS_MODE=internal).
. "$(dirname "$0")/_common.sh"
require_env_file
out=$DEPLOY_DIR/ca-export
mkdir -p "$out"
dc exec -T web cat /data/caddy/pki/authorities/local/root.crt > "$out/medidesk-root-ca.crt.tmp" \
  || { rm -f "$out/medidesk-root-ca.crt.tmp"; echo "No local CA yet (is MEDIDESK_TLS_MODE=internal and web running?)"; exit 1; }
mv "$out/medidesk-root-ca.crt.tmp" "$out/medidesk-root-ca.crt"
echo "Root CA written to $out/medidesk-root-ca.crt"
if command -v openssl >/dev/null 2>&1; then
  openssl x509 -in "$out/medidesk-root-ca.crt" -noout -subject -enddate -fingerprint -sha256
fi
