# deploy/certs

Only used when `MEDIDESK_TLS_MODE=files`. Put the certificate issued by the hospital CA or a
public CA here:

- `fullchain.pem` — server certificate followed by the intermediate certificate(s)
- `privkey.pem` — the matching private key (unencrypted PEM)

The folder is mounted read-only into the `web` container at `/etc/caddy/certs`. Everything here
except this README is ignored by Git. Restrict access to the private key (Linux:
`chmod 600 privkey.pem`, readable by the container user 10002: `chown 10002 privkey.pem`;
Windows: NTFS permissions for administrators only). After replacing the files run
`deploy/scripts/compose.ps1 exec web caddy reload --config /etc/caddy/Caddyfile`.
See `docs/deployment.md`, section "TLS certificates".
