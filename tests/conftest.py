"""Shared fixtures for the Speed Queen tests."""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> Any:
    """Load a captured API response."""
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    enable_custom_integrations: None,
) -> Generator[None]:
    """Make the custom component loadable in every test."""
    yield


@pytest.fixture(name="machines_payload")
def machines_payload_fixture() -> list[dict[str, Any]]:
    """Return a real /rooms/{id}/machines response."""
    return load_fixture("machines.json")


@pytest.fixture(name="geo_boundaries_payload")
def geo_boundaries_payload_fixture() -> dict[str, Any]:
    """Return a trimmed /geoBoundaries/{id} response."""
    return load_fixture("geo_boundaries.json")


@pytest.fixture(name="login_payload")
def login_payload_fixture() -> dict[str, Any]:
    """Return a minimal /auth/login response."""
    return {
        "id": "user-guid",
        "userGuid": "user-guid",
        "organization": {"id": "1162106"},
        "accounts": [{"geoBoundary": {"id": "8455"}}],
    }
