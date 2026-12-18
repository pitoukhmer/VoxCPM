import pytest

from voxcpm import metering


@pytest.fixture(autouse=True)
def meter(tmp_path, monkeypatch):
    """Usage records go to a temporary folder, never to the real data/ folder."""
    m = metering.Meter(tmp_path / "usage")
    monkeypatch.setattr(metering, "_meter", m)
    return m


@pytest.fixture(autouse=True)
def anchor_folder(tmp_path, monkeypatch):
    """Ready-made voice anchors come from a temporary folder, never from the real data/ folder."""
    from voxcpm import anchors

    monkeypatch.setattr(anchors, "_store", anchors.AnchorStore(tmp_path / "anchors"))
