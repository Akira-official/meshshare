"""Small request-network helpers shared by every layer that needs the caller's address."""

from __future__ import annotations

from starlette.requests import HTTPConnection


def client_ip(request: HTTPConnection | None) -> str | None:
    """The real socket peer of a request.

    Mesh Share is reached directly over the LAN, never through a trusted reverse proxy, so
    ``X-Forwarded-For`` is always attacker-controlled. Honouring it would let anyone dodge the
    login throttle, pose as the server PC to skip device approval, or forge the audit trail.
    """
    if request is None or request.client is None:
        return None
    host = request.client.host
    # A dual-stack socket reports IPv4 peers as ::ffff:192.168.1.5 — normalise for readability.
    return host.removeprefix("::ffff:")
