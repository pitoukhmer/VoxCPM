import pytest

from voxcpm import metering


@pytest.fixture(autouse=True)
def meter(tmp_path, monkeypatch):
    """Usage records go to a temporary folder, never to the real data/ folder."""
    m = metering.Meter(tmp_path / "usage")
    monkeypatch.setattr(metering, "_meter", m)
    return m
