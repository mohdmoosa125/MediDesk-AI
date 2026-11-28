"""MediDesk egress probe, run INSIDE the api container by health-check.ps1 / .sh:

    docker compose ... exec -T api python - <mode> [host] < deploy/scripts/container/egress-probe.py

Modes (exit code 0 = as expected, 1 = policy problem, 2 = could not test):
  direct          the API must have NO direct route out: TCP to public IPs (no DNS needed) and to
                  a public name must all fail.
  refused <host>  the egress proxy (HTTPS_PROXY) must refuse a CONNECT to <host>:443. The proxy
                  checks the name before any DNS lookup, so nothing leaves the server.
  allowed <host>  the egress proxy must open a tunnel to <host>:443 (it answers 200 only after
                  it has connected to the host). No request is sent through the tunnel.
Standard library only; prints one line.
"""

import os
import socket
import sys
from urllib.parse import urlsplit

TIMEOUT = 5


def direct() -> int:
    reached = []
    for host, port in (("1.1.1.1", 443), ("8.8.8.8", 443), ("example.com", 443)):
        try:
            with socket.create_connection((host, port), timeout=TIMEOUT):
                reached.append(f"{host}:{port}")
        except OSError:
            pass
    if reached:
        print("REACHABLE " + ", ".join(reached))
        return 1
    print("blocked 1.1.1.1:443, 8.8.8.8:443, example.com:443")
    return 0


def connect_status(host: str) -> str:
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
    parts = urlsplit(proxy)
    if not parts.hostname:
        raise OSError("HTTPS_PROXY is not set in the api container")
    with socket.create_connection((parts.hostname, parts.port or 3128), timeout=TIMEOUT * 3) as s:
        s.settimeout(TIMEOUT * 3)
        s.sendall(f"CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n\r\n".encode("ascii"))
        line = s.recv(256).split(b"\r\n", 1)[0].decode("latin-1")
    fields = line.split()
    return fields[1] if len(fields) > 1 else "?"


def via_proxy(host: str, expect_allowed: bool) -> int:
    try:
        status = connect_status(host)
    except OSError as exc:
        print(f"untested ({type(exc).__name__}: {exc})")
        return 2
    if expect_allowed:
        print(f"proxy answered {status} for {host}:443")
        return 0 if status == "200" else 1
    print(f"proxy answered {status} for {host}:443")
    return 0 if status == "403" else 1


def main(argv: list[str]) -> int:
    mode = argv[0] if argv else "direct"
    if mode == "direct":
        return direct()
    if mode in ("refused", "allowed") and len(argv) > 1:
        return via_proxy(argv[1], expect_allowed=(mode == "allowed"))
    print("usage: egress-probe.py direct | refused <host> | allowed <host>")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
