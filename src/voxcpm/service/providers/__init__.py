"""Provider factory and process-wide singleton accessor."""

from __future__ import annotations

import threading
from contextlib import nullcontext
from typing import ContextManager, Optional

from ..config import TTSConfig, get_config
from .base import ProviderError, ProviderHealth, SynthesisRequest, SynthesisResult, TTSProvider
from .mock_provider import MockTTSProvider
from .remote_provider import RemoteGPUProvider
from .voxcpm_provider import VoxCPMProvider

__all__ = [
    "TTSProvider",
    "SynthesisRequest",
    "SynthesisResult",
    "ProviderError",
    "ProviderHealth",
    "MockTTSProvider",
    "VoxCPMProvider",
    "RemoteGPUProvider",
    "build_provider",
    "get_provider",
    "set_provider",
    "reset_provider",
    "synthesis_lock",
    "synthesis_slot",
]

# Serialises model access so concurrent requests don't exhaust RAM/VRAM.
synthesis_lock = threading.Lock()


def synthesis_slot(provider: TTSProvider) -> ContextManager:
    """The lock protects memory on this computer. A GPU worker has its own limit
    (GPU_WORKER_MAX_CONCURRENCY), enforced inside the provider."""
    return nullcontext() if isinstance(provider, RemoteGPUProvider) else synthesis_lock


_PROVIDER: Optional[TTSProvider] = None
_PROVIDER_LOCK = threading.Lock()


def build_provider(config: Optional[TTSConfig] = None) -> TTSProvider:
    """Construct (but do not necessarily load) a provider from config."""
    cfg = config or get_config()
    kind = cfg.effective_provider()
    if kind == "mock":
        return MockTTSProvider()
    if kind == "voxcpm":
        return VoxCPMProvider(model=cfg.model, device=cfg.device)
    if kind == "remote":
        return RemoteGPUProvider(cfg)
    raise ValueError(f"Unknown TTS_BACKEND '{cfg.provider}'. Supported: 'mock', 'voxcpm', 'remote'.")


def get_provider() -> TTSProvider:
    """Return the process-wide provider, building + loading it on first use."""
    global _PROVIDER
    if _PROVIDER is None:
        with _PROVIDER_LOCK:
            if _PROVIDER is None:
                prov = build_provider()
                prov.load()
                _PROVIDER = prov
    return _PROVIDER


def set_provider(provider: Optional[TTSProvider]) -> None:
    """Install a specific provider instance (used by server.py and tests)."""
    global _PROVIDER
    with _PROVIDER_LOCK:
        _PROVIDER = provider


def reset_provider() -> None:
    set_provider(None)
