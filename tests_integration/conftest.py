"""Tests for the Home Assistant integration. They need `pytest-homeassistant-custom-component`
(a separate environment from the gateway tests, see docs/development.md)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    yield
