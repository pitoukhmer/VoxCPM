"""Shared pieces for the GPU worker tests. Nothing here loads the real model."""

from __future__ import annotations

import base64
import hashlib
import io
import threading
import time

import numpy as np
import soundfile as sf

from gpu_worker.config import WorkerConfig
from gpu_worker.engine import MockEngine

TOKEN = "test-token-" + "x" * 32
AUTH = {"Authorization": f"Bearer {TOKEN}", "X-Contract-Version": "1"}


def make_config(tmp_path, **changes) -> WorkerConfig:
    return WorkerConfig(**{"auth_token": TOKEN, "output_dir": tmp_path / "out", "mode": "mock", **changes})


def recording(seconds=1.0, rate=16000, fmt="WAV", channels=1) -> bytes:
    t = np.arange(int(seconds * rate)) / rate
    tone = 0.3 * np.sin(2 * np.pi * 220 * t)
    buffer = io.BytesIO()
    sf.write(buffer, np.stack([tone] * channels, axis=1), rate, format=fmt)
    return buffer.getvalue()


def reference(data: bytes, /, **changes) -> dict:
    body = {
        "encoding": "base64",
        "sha256": hashlib.sha256(data).hexdigest(),
        "data": base64.b64encode(data).decode(),
    }
    return {**body, **changes}


def job(job_id="job-1", voice=None, options=None, **changes) -> dict:
    """The body exactly as RemoteGPUProvider builds it."""
    body = {
        "contract_version": "1",
        "job_id": job_id,
        "text": "សួស្តី hello",
        "language": None,
        "voice": {"instruction": "", "seed": None, "reference_audio": None, "reference_text": None, **(voice or {})},
        "options": {"cfg_value": 2.0, "inference_timesteps": 10, "denoise": False, **(options or {})},
        "output_format": "wav",
        "max_audio_seconds": None,
    }
    return {**body, **changes}


class SlowEngine(MockEngine):
    """Works until it is released, checking for cancellation the way the model does between steps."""

    def __init__(self):
        self.release, self.runs, self.closed = threading.Event(), 0, False
        self.references = []

    def generate(self, work, reference_path, checkpoint):
        self.runs += 1
        self.references.append(reference_path)
        while not self.release.wait(0.005):
            checkpoint()
        return super().generate(work, reference_path, checkpoint)

    def close(self):
        self.closed = True


def wait_for(condition, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if result := condition():
            return result
        time.sleep(0.005)
    raise AssertionError("timed out")


def wait_status(client, job_id, *wanted):
    def check():
        body = client.get(f"/v1/jobs/{job_id}").json()
        return body if body["status"] in wanted else None

    return wait_for(check)
