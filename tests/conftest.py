"""Shared fixtures: small hand-verifiable flights with known answers."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.telemetry import build_flight  # noqa: E402
from tests.ulog_writer import build_test_ulog  # noqa: E402


def make_flight(streams: dict[str, dict], name: str = "test", messages: pd.DataFrame | None = None, **kw):
    raw = {k: pd.DataFrame(v) for k, v in streams.items()}
    if messages is not None:
        kw["messages"] = messages
    return build_flight(name, "csv", raw, **kw)


@pytest.fixture(scope="session")
def ulog_bytes() -> bytes:
    return build_test_ulog()


@pytest.fixture(scope="session")
def demo_a():
    from core.demo import load_demo
    return load_demo("A")


@pytest.fixture(scope="session")
def demo_b():
    from core.demo import load_demo
    return load_demo("B")


@pytest.fixture
def rng():
    return np.random.default_rng(0)
