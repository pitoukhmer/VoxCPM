"""What makes the audio: the real VoxCPM model, or a test tone.

An engine is loaded and used by one thread only (see jobs.py). Compiled CUDA code is tied
to the thread that first ran it.
"""

from __future__ import annotations

import abc
import hashlib
import json
import logging
import zlib
from pathlib import Path
from typing import Any, Callable, Optional, Tuple

import numpy as np

from .schema import Work

logger = logging.getLogger("gpu_worker")

# Called often while audio is being made. Raises to stop the work.
Checkpoint = Callable[[], None]
Audio = Tuple[np.ndarray, int, Optional[int]]  # samples, sample rate, seed that was used


class SetupError(ValueError):
    """The worker is set up wrongly. The message is safe to log: it has no paths or secrets."""


class Engine(abc.ABC):
    model_version = "unknown"
    device = "unknown"

    @abc.abstractmethod
    def load(self) -> None: ...

    @abc.abstractmethod
    def generate(self, work: Work, reference_path: Optional[Path], checkpoint: Checkpoint) -> Audio: ...

    def close(self) -> None:
        """Free the model's memory."""


class MockEngine(Engine):
    """A tone as long as the text would be. For tests: it must never be mistaken for a voice."""

    model_version = "mock"
    device = "cpu"

    def load(self) -> None:
        pass

    def generate(self, work: Work, reference_path: Optional[Path], checkpoint: Checkpoint) -> Audio:
        checkpoint()
        rate = 48000
        seed = work.seed if work.seed is not None else zlib.crc32(work.text.encode())
        t = np.arange(int(max(0.25, len(work.text) * 0.06) * rate), dtype=np.float32) / rate
        return 0.2 * np.sin(2 * np.pi * (220 + seed % 110) * t), rate, seed


def fingerprint(model_dir: Path) -> str:
    """Changes whenever the weights or the model settings change."""
    h = hashlib.sha256()
    for name in ("config.json", "model.safetensors", "pytorch_model.bin", "audiovae.safetensors", "audiovae.pth"):
        path = model_dir / name
        if path.is_file():
            h.update(name.encode())
            with path.open("rb") as f:
                while block := f.read(8 * 1024 * 1024):
                    h.update(block)
    return h.hexdigest()[:12]


class VoxCPMEngine(Engine):
    def __init__(self, model_dir: str, device: str = "cuda", denoiser: bool = False) -> None:
        self._dir, self._wanted, self._denoiser = Path(model_dir), device, denoiser
        self._model: Any = None
        self._checkpoint: Optional[Checkpoint] = None

    def load(self) -> None:
        # Only files that are already here are used, so the worker never downloads a model.
        config = self._dir / "config.json"
        if not config.is_file():
            raise SetupError("the model folder has no readable VoxCPM model (no config.json)")
        architecture = str(json.loads(config.read_text(encoding="utf-8")).get("architecture", "")).lower()
        if architecture != "voxcpm2":
            raise SetupError("this worker needs a VoxCPM2 model")

        from voxcpm import VoxCPM
        from voxcpm.model.utils import resolve_runtime_device

        try:
            self.device = resolve_runtime_device(self._wanted)
        except ValueError:
            raise SetupError(f"the device '{self._wanted}' is not available on this computer") from None
        self.model_version = f"{architecture}-{fingerprint(self._dir)}"
        self._model = VoxCPM.from_pretrained(
            str(self._dir),
            load_denoiser=self._denoiser,
            local_files_only=True,
            optimize=self.device.startswith("cuda"),
            device=self.device,
        )
        # The decoder runs once for every 0.16 s of audio, also when the rest of the model is compiled.
        self._model.tts_model.feat_decoder.register_forward_pre_hook(self._on_step)

    def _on_step(self, *_: Any) -> None:
        if self._checkpoint is not None:
            self._checkpoint()

    def generate(self, work: Work, reference_path: Optional[Path], checkpoint: Checkpoint) -> Audio:
        # The same choices as the app's own VoxCPMDemo.generate_tts_audio (see voxcpm.voice_policy):
        # a voice with a recording is made in one pass, with its seed, and never retried with another seed.
        from voxcpm.voice_policy import generation_kwargs

        kwargs, mode = generation_kwargs(
            work.text,
            instruction=work.instruction,
            reference_path=str(reference_path) if reference_path is not None else None,
            reference_text=work.reference_text,
        )
        logger.info("voice mode=%s single_pass=%s", mode, kwargs["chunk_long_text"] is False)
        self._checkpoint = checkpoint
        try:
            audio = self._model.generate(
                cfg_value=work.cfg_value,
                inference_timesteps=work.steps,
                normalize=True,
                denoise=work.denoise,
                seed=work.seed,
                **kwargs,
            )
        finally:
            self._checkpoint = None
            self._log_memory()
        model = self._model.tts_model
        return np.asarray(audio, dtype=np.float32), int(model.sample_rate), getattr(model, "last_successful_seed", None)

    def _log_memory(self) -> None:
        if self.device.startswith("cuda"):
            import torch

            logger.info("gpu memory peak_mb=%d", torch.cuda.max_memory_allocated() // 2**20)

    def close(self) -> None:
        self._model = None
        if self.device.startswith("cuda"):
            import torch

            torch.cuda.empty_cache()
