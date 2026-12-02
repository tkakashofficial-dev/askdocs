"""Smoke test: the package imports and exposes a version."""

import askdocs


def test_package_has_version() -> None:
    assert askdocs.__version__ == "0.1.0"
