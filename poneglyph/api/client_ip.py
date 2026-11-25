"""Who is asking: the client address and the key its rate-limit buckets use (P21, ADR 0034).

Pure functions, no I/O. The address is the direct peer unless that peer is a trusted proxy
(Caddy in production, TRUSTED_PROXIES), in which case X-Forwarded-For is read from the right,
skipping trusted proxies, so a client can't choose its own address by sending the header.
"""

import ipaddress
from collections.abc import Sequence

type Network = ipaddress.IPv4Network | ipaddress.IPv6Network
type Address = ipaddress.IPv4Address | ipaddress.IPv6Address


def parse_networks(values: Sequence[str]) -> list[Network]:
    """TRUSTED_PROXIES entries (single addresses or CIDRs) as networks."""
    return [ipaddress.ip_network(value.strip(), strict=False) for value in values if value.strip()]


def _parse(value: str) -> Address | None:
    try:
        return ipaddress.ip_address(value.strip())
    except ValueError:
        return None


def _is_trusted(address: Address, trusted: Sequence[Network]) -> bool:
    return any(address in network for network in trusted)


def client_address(peer: str, forwarded_for: str | None, trusted: Sequence[Network]) -> str:
    """The client's address: the peer, or (only behind a trusted proxy) the right-most
    X-Forwarded-For entry that isn't itself a trusted proxy."""
    peer_address = _parse(peer)
    if peer_address is None or not trusted or not _is_trusted(peer_address, trusted):
        return peer
    if not forwarded_for:
        return peer
    for entry in reversed(forwarded_for.split(",")):
        address = _parse(entry)
        if address is None:
            return peer  # malformed: don't trust any of it
        if not _is_trusted(address, trusted):
            return str(address)
    return peer


def bucket_key(address: str) -> str:
    """IPv4: the full address. IPv6: its /64 (one host usually owns a whole /64, so keying by
    full address would let it rotate). IPv4-mapped IPv6 counts as IPv4. Anything that isn't an
    IP (TestClient's "testclient") is used as is."""
    parsed = _parse(address)
    if parsed is None:
        return address
    if isinstance(parsed, ipaddress.IPv6Address):
        if parsed.ipv4_mapped is not None:
            return str(parsed.ipv4_mapped)
        return str(ipaddress.IPv6Network(f"{parsed}/64", strict=False))
    return str(parsed)
