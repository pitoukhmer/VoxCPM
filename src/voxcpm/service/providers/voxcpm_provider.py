"""VoxCPM provider: a thin wrapper over the existing app-level ``VoxCPMDemo``.

Design goal: *do not change inference behavior*. This provider either reuses an
already-constructed ``VoxCPMDemo`` (the one ``server.py`` builds today) or lazily
builds one from config. ``synthesize()`` delegates straight to
``generate_tts_audio(...)`` with the same arguments the API passes today.

The heavy import of ``app`` (Gradio + torch) happens inside ``load()`` so that
mock mode / tests never pay for it and startup failure is graceful.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from .base import ProviderHealth, SynthesisRequest, SynthesisResult, TTSProvider

logger = logging.getLogger(__name__)

# VoxCPM2 emits 48 kHz; used only as a pre-generation default for /ready reporting.
_DEFAULT_SR = 48000


class VoxCPMProvider(TTSProvider):
    name = "voxcpm"

    def __init__(self, model: str, device: str = "auto", demo: Optional[Any] = None) -> None:
        self._model = model
        self._configured_device = device
        self._demo = demo
        self._ready = demo is not None
        self._sample_rate = _DEFAULT_SR
        self._load_error: str = ""

    def load(self) -> None:
        if self._demo is not None:
            self._ready = True
            self._capture_device()
            return
        try:
            # Lazy, heavy import — only when a real model is actually needed.
            from app import VoxCPMDemo  # type: ignore

            logger.info("Loading VoxCPMDemo (model=%s, device=%s)", self._safe_model(), self._configured_device)
            self._demo = VoxCPMDemo(model_id=self._model, device=self._configured_device)
            self._ready = True
            self._load_error = ""
            self._capture_device()
        except Exception as exc:  # pragma: no cover - exercised only with real deps
            self._ready = False
            self._load_error = f"{type(exc).__name__}: {exc}"
            logger.error("VoxCPM model failed to load: %s", self._load_error)
            raise

    def attach_demo(self, demo: Any) -> None:
        """Allow server.py to hand in a pre-built demo so there is exactly one model."""
        self._demo = demo
        self._ready = demo is not None
        self._capture_device()

    def _capture_device(self) -> None:
        dev = getattr(self._demo, "device", None)
        if isinstance(dev, str) and dev:
            self._configured_device = dev

    def _safe_model(self) -> str:
        import os
        from pathlib import Path

        if os.path.sep in self._model and Path(self._model).exists():
            return f"local:{Path(self._model).name}"
        return self._model

    @property
    def is_ready(self) -> bool:
        return self._ready and self._demo is not None

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    @property
    def device(self) -> str:
        return self._configured_device

    @property
    def model_version(self) -> str:
        return self._safe_model()

    def synthesize(self, req: SynthesisRequest) -> SynthesisResult:
        if self._demo is None:
            raise RuntimeError("VoxCPM model not initialized.")
        sr, wav, seed = self._demo.generate_tts_audio(
            text_input=req.text,
            control_instruction=req.control_instruction or "",
            reference_wav_path_input=req.reference_wav_path,
            prompt_text=req.prompt_text or "",
            cfg_value_input=req.cfg_value,
            inference_timesteps=int(req.inference_timesteps),
            denoise=req.denoise,
            seed=req.seed,
        )
        self._sample_rate = int(sr)
        duration = round(len(wav) / float(sr), 3) if sr else 0.0
        return SynthesisResult(
            sample_rate=int(sr),
            audio=wav,
            seed=seed,
            provider=self.name,
            device=self._configured_device,
            duration_s=duration,
            model_version=self._safe_model(),
        )

    def health(self) -> ProviderHealth:
        return ProviderHealth(
            name=self.name,
            ready=self.is_ready,
            device=self._configured_device,
            model=self._safe_model(),
            detail="" if self.is_ready else (self._load_error or "model not loaded"),
        )
