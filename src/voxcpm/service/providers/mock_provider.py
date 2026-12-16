"""Deterministic mock TTS provider.

Produces a short sine tone whose length scales with the input text. Requires no
model, no torch, and no network — so the full API and test suite can run without
loading the 4.3 GB VoxCPM weights. Output is deterministic for a given (text, seed).
"""

from __future__ import annotations

import numpy as np

from .base import ProviderHealth, SynthesisRequest, SynthesisResult, TTSProvider


class MockTTSProvider(TTSProvider):
    name = "mock"

    def __init__(self, sample_rate: int = 24000, model: str = "mock", device: str = "cpu") -> None:
        self._sample_rate = int(sample_rate)
        self._model = model
        self._device = device
        self._ready = False

    def load(self) -> None:
        self._ready = True

    @property
    def is_ready(self) -> bool:
        return self._ready

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    @property
    def device(self) -> str:
        return self._device

    @property
    def model_version(self) -> str:
        return self._model

    def synthesize(self, req: SynthesisRequest) -> SynthesisResult:
        if not self._ready:
            self.load()
        # Duration: ~60 ms per character, clamped to a sane range.
        n_chars = max(1, len(req.text.strip()))
        duration_s = min(30.0, max(0.25, n_chars * 0.06))
        n_samples = int(duration_s * self._sample_rate)

        seed = req.seed if req.seed is not None else (abs(hash(req.text)) % (2**31 - 1)) or 1
        rng = np.random.default_rng(seed)
        # A stable 220 Hz tone + tiny deterministic noise so it decodes as real audio.
        t = np.arange(n_samples, dtype=np.float32) / self._sample_rate
        freq = 220.0 + (seed % 110)
        audio = 0.2 * np.sin(2 * np.pi * freq * t).astype(np.float32)
        audio += 0.001 * rng.standard_normal(n_samples).astype(np.float32)
        # Gentle fade in/out to avoid clicks.
        fade = min(int(0.01 * self._sample_rate), n_samples // 2)
        if fade > 0:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            audio[:fade] *= ramp
            audio[-fade:] *= ramp[::-1]

        return SynthesisResult(
            sample_rate=self._sample_rate,
            audio=audio,
            seed=seed,
            provider=self.name,
            device=self._device,
            duration_s=round(duration_s, 3),
            model_version=self._model,
        )

    def health(self) -> ProviderHealth:
        return ProviderHealth(
            name=self.name,
            ready=self._ready,
            device=self._device,
            model=self._model,
            detail="mock provider (no model loaded)",
        )
