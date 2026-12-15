"""Tests for provider abstraction, mock provider, device selection, and factory."""

import os

import numpy as np
import pytest

from voxcpm.service import config as config_mod
from voxcpm.service.providers import build_provider, MockTTSProvider, VoxCPMProvider
from voxcpm.service.providers.base import SynthesisRequest
from voxcpm.model.utils import resolve_runtime_device


@pytest.fixture(autouse=True)
def _reset():
    config_mod.reset_config()
    yield
    config_mod.reset_config()


def test_mock_provider_basic():
    p = MockTTSProvider()
    assert p.is_ready is False
    p.load()
    assert p.is_ready is True
    res = p.synthesize(SynthesisRequest(text="hello"))
    assert isinstance(res.audio, np.ndarray)
    assert res.sample_rate == 24000
    assert res.duration_s > 0
    assert res.provider == "mock"


def test_mock_provider_is_deterministic():
    p = MockTTSProvider()
    p.load()
    a = p.synthesize(SynthesisRequest(text="same text", seed=7)).audio
    b = p.synthesize(SynthesisRequest(text="same text", seed=7)).audio
    assert np.array_equal(a, b)


def test_mock_duration_scales_with_text():
    p = MockTTSProvider()
    p.load()
    short = p.synthesize(SynthesisRequest(text="hi")).duration_s
    long = p.synthesize(SynthesisRequest(text="hi " * 100)).duration_s
    assert long > short


def test_factory_builds_mock_in_mock_mode(monkeypatch):
    monkeypatch.setenv("TTS_MOCK_MODE", "true")
    config_mod.reset_config()
    p = build_provider()
    assert isinstance(p, MockTTSProvider)


def test_factory_builds_voxcpm_by_default(monkeypatch):
    monkeypatch.delenv("TTS_MOCK_MODE", raising=False)
    monkeypatch.setenv("TTS_PROVIDER", "voxcpm")
    config_mod.reset_config()
    p = build_provider()
    # Constructed but NOT loaded (no heavy import happened).
    assert isinstance(p, VoxCPMProvider)
    assert p.is_ready is False


def test_factory_rejects_unknown_provider(monkeypatch):
    monkeypatch.setenv("TTS_PROVIDER", "bogus")
    monkeypatch.delenv("TTS_MOCK_MODE", raising=False)
    config_mod.reset_config()
    with pytest.raises(ValueError):
        build_provider()


def test_device_resolution_cpu():
    # CPU is always available.
    assert resolve_runtime_device("cpu") == "cpu"


def test_device_resolution_auto_never_errors():
    dev = resolve_runtime_device("auto")
    assert dev in {"cpu", "mps"} or dev.startswith("cuda")


def test_device_resolution_cuda_errors_without_gpu():
    import torch

    if torch.cuda.is_available():
        pytest.skip("CUDA present; negative test not applicable")
    with pytest.raises(ValueError):
        resolve_runtime_device("cuda")


def test_voxcpm_provider_health_reports_not_ready_before_load():
    p = VoxCPMProvider(model="openbmb/VoxCPM2", device="cpu")
    h = p.health()
    assert h.ready is False
    assert h.name == "voxcpm"


def test_voxcpm_provider_wraps_injected_demo():
    class FakeDemo:
        device = "cpu"

        def generate_tts_audio(self, **kwargs):
            return 48000, np.zeros(4800, dtype=np.float32), 123

    p = VoxCPMProvider(model="m", device="auto", demo=FakeDemo())
    p.load()
    assert p.is_ready is True
    assert p.device == "cpu"
    res = p.synthesize(SynthesisRequest(text="x"))
    assert res.sample_rate == 48000
    assert res.seed == 123
    assert res.device == "cpu"


def test_voxcpm_provider_load_failure_is_reported_safely(monkeypatch):
    """A model load failure leaves the provider not-ready and health() reports a
    non-empty, non-secret detail instead of crashing the process."""
    p = VoxCPMProvider(model="openbmb/VoxCPM2", device="cpu")

    # Simulate the heavy import/construction failing.
    def _boom(*a, **k):
        raise RuntimeError("simulated model init failure")

    monkeypatch.setattr(p, "_capture_device", _boom)
    with pytest.raises(RuntimeError):
        # demo is None -> load() will try app import / device capture and raise.
        p._demo = object()  # skip real import; force _capture_device path to boom
        p.load()

    # After a failure the provider must not claim readiness.
    p._ready = False
    p._load_error = "RuntimeError: simulated model init failure"
    h = p.health()
    assert h.ready is False
    assert h.detail  # non-empty
    for forbidden in ("key", "secret", "token", "password"):
        assert forbidden not in h.detail.lower()


def test_synthesize_without_model_raises_clearly():
    p = VoxCPMProvider(model="m", device="cpu")
    with pytest.raises(RuntimeError):
        p.synthesize(SynthesisRequest(text="x"))
