"""Client address and bucket key (P21): pure functions."""

from poneglyph.api.client_ip import bucket_key, client_address, parse_networks

CADDY = parse_networks(["10.0.0.2", "fd00::/8"])


def test_ipv4_is_keyed_by_full_address() -> None:
    assert bucket_key("203.0.113.7") == "203.0.113.7"
    assert bucket_key("203.0.113.8") != bucket_key("203.0.113.7")


def test_ipv6_is_keyed_by_its_64() -> None:
    a = bucket_key("2001:db8:1:2::1")
    b = bucket_key("2001:db8:1:2:ffff:ffff:ffff:fffe")
    other = bucket_key("2001:db8:1:3::1")
    assert a == b == "2001:db8:1:2::/64"
    assert other != a


def test_ipv4_mapped_ipv6_counts_as_ipv4() -> None:
    assert bucket_key("::ffff:203.0.113.7") == "203.0.113.7"


def test_non_ip_peer_is_used_as_is() -> None:
    assert bucket_key("testclient") == "testclient"


def test_forwarded_for_is_ignored_from_an_untrusted_peer() -> None:
    assert client_address("198.51.100.1", "203.0.113.7", CADDY) == "198.51.100.1"
    assert client_address("198.51.100.1", "203.0.113.7", []) == "198.51.100.1"


def test_forwarded_for_from_trusted_proxy_with_ipv6_client() -> None:
    address = client_address("10.0.0.2", "2001:db8:1:2::abcd", CADDY)
    assert address == "2001:db8:1:2::abcd"
    assert bucket_key(address) == "2001:db8:1:2::/64"


def test_spoofed_left_entries_are_skipped() -> None:
    # A client sent "X-Forwarded-For: 1.1.1.1"; Caddy appended the real address.
    assert client_address("10.0.0.2", "1.1.1.1, 203.0.113.7", CADDY) == "203.0.113.7"


def test_chain_of_trusted_proxies() -> None:
    assert client_address("10.0.0.2", "203.0.113.7, fd00::5", CADDY) == "203.0.113.7"


def test_malformed_entry_falls_back_to_the_peer() -> None:
    assert client_address("10.0.0.2", "203.0.113.7, not-an-ip", CADDY) == "10.0.0.2"
    assert client_address("10.0.0.2", "", CADDY) == "10.0.0.2"
