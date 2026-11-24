"""The autouse fixture in conftest.py blocks connections off this machine (P11)."""

import socket

import pytest

from tests.conftest import NetworkBlockedError


def test_connections_off_this_machine_are_refused() -> None:
    with (
        socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock,
        pytest.raises(NetworkBlockedError),
    ):
        sock.connect(("192.0.2.1", 443))  # TEST-NET-1: never routable


def test_llm_mode_is_forced_to_replay() -> None:
    from poneglyph.config import get_settings

    assert get_settings().llm_mode == "replay"
