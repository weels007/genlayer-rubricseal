"""Shared test configuration for all four RubricSeal suites.

Suites:
  tests/direct/       core behaviour, direct mode (offline, mocked LLM/web)
  tests/adversarial/  hostile inputs, direct mode (offline, mocked LLM/web)
  tests/integration/  method-level live-network tests (gltest)
  tests/e2e/          full user journey, live network (gltest)

This conftest is deliberately import-light (no gltest import) so the
offline suites run under plain pytest. Its presence puts tests/ on
sys.path, which is how every suite imports the shared helpers
(``from helpers import ...`` / ``from live_helpers import ...``).
Each test is auto-marked with its suite name.
"""

import pathlib

import pytest

SUITES = ("direct", "adversarial", "integration", "e2e", "live_canonical")


def pytest_collection_modifyitems(items):
    for item in items:
        parts = pathlib.Path(str(item.fspath)).parts
        for suite in SUITES:
            if suite in parts:
                item.add_marker(getattr(pytest.mark, suite))
                break
