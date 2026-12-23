"""Which computers count as this PC when the app runs in a container.

The port of the container is published on this PC only. A request of the browser then arrives from the gateway of
the container's network, so the check for this PC would refuse it. Docker Compose names that gateway in
`COMPANION_LOCAL_PEERS`, right beside the line that publishes the port. A native start has no such setting.
"""

from __future__ import annotations

from ipaddress import IPv4Address, ip_address
from pathlib import Path

from starlette.types import ASGIApp, Receive, Scope, Send

ROUTES = Path("/proc/net/route")
GATEWAY = "gateway"


def local_peers(setting: str, routes: Path = ROUTES) -> frozenset[str]:
    """Read a list of addresses. The word `gateway` stands for the gateway of the container's network."""
    peers: set[str] = set()
    for name in filter(None, (part.strip() for part in setting.split(","))):
        if name == GATEWAY:
            peers.update(_gateways(routes))
            continue
        try:
            peers.add(str(ip_address(name)))
        except ValueError:
            raise ValueError(f"COMPANION_LOCAL_PEERS takes addresses and the word gateway, not {name!r}.") from None
    return frozenset(peers)


def _gateways(routes: Path) -> set[str]:
    try:
        rows = [line.split() for line in routes.read_text(encoding="ascii").splitlines()[1:]]
    except OSError:
        return set()
    # The kernel writes addresses as hexadecimal numbers, last byte first. Destination 0 is the way out.
    return {
        str(IPv4Address(bytes.fromhex(row[2])[::-1]))
        for row in rows if len(row) > 2 and row[1] == "00000000" and row[2] != "00000000"
    }


class LocalPeers:
    """Let requests from these addresses count as requests from this PC. Host and origin are checked as always."""

    def __init__(self, app: ASGIApp, *, peers: frozenset[str]) -> None:
        self.app = app
        self.peers = peers

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        client = scope.get("client")
        if client and client[0] in self.peers:
            scope = {**scope, "client": ("127.0.0.1", client[1])}
        await self.app(scope, receive, send)
