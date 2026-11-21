"""Smoke test: the package imports and exposes a version string."""

import poneglyph


def test_package_has_version() -> None:
    assert isinstance(poneglyph.__version__, str)
    assert poneglyph.__version__ != ""
