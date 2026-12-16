"""Jobs: one at a time, kept in memory, with audio in a controlled folder for a short while.

One thread loads the model and makes all audio. Everything private in a job (text, reference
recording) is dropped when the job ends, and finished audio is deleted after its time is up.
"""

from __future__ import annotations

import hashlib
import io
import logging
import os
import shutil
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Deque, Dict, Optional

import numpy as np
import soundfile as sf

from .config import WorkerConfig
from .engine import Engine, SetupError
from .schema import JobError, Work

logger = logging.getLogger("gpu_worker")

_FINISHED = {"completed", "failed", "cancelled"}
_PREFIX = "job_"
# How long past its time limit a job may take to reach the next step before the worker counts as stuck.
_STUCK_SECONDS = 30.0


class _Cancelled(Exception):
    pass


@dataclass
class Job:
    id: str
    work: Optional[Work]
    status: str = "queued"
    created: float = field(default_factory=time.monotonic)
    started: float = 0.0
    finished: float = 0.0
    cancel: bool = False
    path: Optional[Path] = None
    audio: Optional[Dict[str, Any]] = None
    seed: Optional[int] = None
    error: Optional[Dict[str, str]] = None


class JobRunner:
    def __init__(self, config: WorkerConfig, engine: Engine) -> None:
        self.config, self.engine = config, engine
        self.ready = False
        self._dir = config.output_dir
        self._tmp = config.output_dir / "tmp"
        self._jobs: Dict[str, Job] = {}
        self._waiting: Deque[Job] = deque()
        self._running: Optional[Job] = None
        self._stopping = False
        self._changed = threading.Condition()
        self._thread = threading.Thread(target=self._main, name="gpu-worker", daemon=True)
        self._janitor = threading.Thread(target=self._clean_forever, name="gpu-worker-cleanup", daemon=True)

    # ── Life of the worker ────────────────────────────────────────────────

    def start(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._remove_leftovers()
        self._tmp.mkdir(mode=0o700)
        self._thread.start()
        self._janitor.start()

    def stop(self, wait: float = 20.0) -> None:
        """Stop the running job at its next step, then remove everything this worker wrote."""
        with self._changed:
            self._stopping, self.ready = True, False
            for job in self._jobs.values():
                self._request_cancel(job)
            self._changed.notify_all()
        self._thread.join(wait)
        if self._thread.is_alive():
            logger.warning("the model did not stop in time")
        self._remove_leftovers()

    def _remove_leftovers(self) -> None:
        """Only files this worker makes. Anything else in the folder is left alone."""
        for path in self._dir.glob(f"{_PREFIX}*.wav"):
            path.unlink(missing_ok=True)
        if self._tmp.is_dir() and not self._tmp.is_symlink():
            shutil.rmtree(self._tmp, ignore_errors=True)

    @property
    def stuck(self) -> bool:
        job = self._running
        return job is not None and time.monotonic() - job.started > self.config.timeout_seconds + _STUCK_SECONDS

    # ── Called by the API ─────────────────────────────────────────────────

    def known(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._changed:
            job = self._jobs.get(job_id)
            return self._view(job) if job else None

    def submit(self, job_id: str, work: Work) -> Dict[str, Any]:
        with self._changed:
            if job_id in self._jobs:  # a repeated request never makes audio twice
                return self._view(self._jobs[job_id])
            if not self.ready or self._stopping:
                raise JobError("not_ready", "The model is not loaded.", 503)
            # The place for the running job, plus the waiting places.
            if len(self._waiting) + (self._running is not None) >= self.config.max_concurrency + self.config.max_queue:
                raise JobError("busy", "The worker is at its limit.", 429)
            job = self._jobs[job_id] = Job(job_id, work)
            self._waiting.append(job)
            self._changed.notify_all()
            return self._view(job)

    def cancel(self, job_id: str) -> Dict[str, Any]:
        with self._changed:
            job = self._jobs.get(job_id)
            if job is None:
                # Remembered, so a request that arrives after its own cancellation does not run.
                job = self._jobs[job_id] = Job(job_id, None, status="cancelled", finished=time.monotonic())
            self._request_cancel(job)
            return self._view(job)

    def audio(self, job_id: str) -> Optional[bytes]:
        with self._changed:
            job = self._jobs.get(job_id)
            path = job.path if job else None
        try:
            return path.read_bytes() if path else None
        except OSError:
            return None

    def _request_cancel(self, job: Job) -> None:
        if job.status == "queued":
            self._waiting.remove(job)
            self._finish(job, "cancelled")
        elif job.status == "running":
            job.cancel = True

    def _view(self, job: Job) -> Dict[str, Any]:
        return {
            "job_id": job.id,
            "status": job.status,
            "model_version": self.engine.model_version,
            "seed": job.seed,
            "audio": job.audio,
            "error": job.error,
        }

    # ── The worker thread ─────────────────────────────────────────────────

    def _main(self) -> None:
        began = time.monotonic()
        try:
            self.engine.load()
        except Exception as exc:
            logger.error("model not loaded: %s", _describe(exc))
            return
        logger.info(
            "model loaded version=%s device=%s seconds=%.1f",
            self.engine.model_version,
            self.engine.device,
            time.monotonic() - began,
        )
        with self._changed:
            self.ready = not self._stopping
        while True:
            with self._changed:
                while not self._waiting and not self._stopping:
                    self._changed.wait()
                if self._stopping:
                    break
                job = self._running = self._waiting.popleft()
                job.status, job.started = "running", time.monotonic()
            self._run(job)
        self.engine.close()

    def _run(self, job: Job) -> None:
        status, error = "failed", None
        folder = self._tmp / uuid.uuid4().hex
        try:
            self._make(job, folder)
            status = "completed"
        except _Cancelled:
            status = "cancelled"
        except JobError as exc:
            error = {"code": exc.code, "message": exc.message}
        except Exception as exc:
            logger.error("job %s failed: %s", job.id, _describe(exc))
            if type(exc).__name__ == "OutOfMemoryError":
                error = {"code": "out_of_memory", "message": "The GPU ran out of memory."}
                self._free_memory()
            else:
                error = {"code": "generation_failed", "message": "The audio could not be made."}
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        with self._changed:
            self._running = None
            job.error = error
            if job.cancel and status == "completed":  # cancelled at the very end
                status = "cancelled"
            if status != "completed":
                self._delete_audio(job)
            self._finish(job, status)
        logger.info(
            "job %s %s code=%s run_s=%.2f audio_s=%s",
            job.id,
            status,
            error["code"] if error else "-",
            job.finished - job.started,
            job.audio["duration_seconds"] if job.audio else "-",
        )

    def _make(self, job: Job, folder: Path) -> None:
        work = job.work
        assert work is not None
        deadline = job.started + self.config.timeout_seconds

        def checkpoint() -> None:
            if job.cancel:
                raise _Cancelled()
            if time.monotonic() > deadline:
                raise JobError("timeout", "The job took too long.")

        reference = None
        if work.reference is not None:
            folder.mkdir(mode=0o700)
            reference = folder / "reference.wav"
            sf.write(reference, work.reference, work.reference_rate, subtype="PCM_16")
        samples, rate, seed = self.engine.generate(work, reference, checkpoint)
        checkpoint()
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        if not len(samples) or not np.isfinite(samples).all():
            raise JobError("generation_failed", "The model returned no usable audio.")
        seconds = len(samples) / rate
        if work.max_audio_seconds and seconds > work.max_audio_seconds:
            raise JobError("audio_too_long", "The audio is longer than allowed.")
        buffer = io.BytesIO()
        sf.write(buffer, np.clip(samples, -1.0, 1.0), rate, format="WAV", subtype="PCM_16")
        data = buffer.getvalue()
        path = self._dir / f"{_PREFIX}{uuid.uuid4().hex}.wav"
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            job.path = path
            f.write(data)
        job.seed = seed
        job.audio = {
            "sha256": hashlib.sha256(data).hexdigest(),
            "duration_seconds": round(seconds, 3),
            "sample_rate": rate,
        }

    @staticmethod
    def _free_memory() -> None:
        try:
            import torch

            torch.cuda.empty_cache()
        except Exception:
            logger.warning("gpu memory could not be freed")

    # ── Tidying up ────────────────────────────────────────────────────────

    def _finish(self, job: Job, status: str) -> None:
        job.status, job.finished, job.work = status, time.monotonic(), None

    @staticmethod
    def _delete_audio(job: Job) -> None:
        if job.path:
            job.path.unlink(missing_ok=True)
        job.path = job.audio = None

    def clean(self) -> None:
        """Delete audio and forget jobs whose time is up."""
        now = time.monotonic()
        with self._changed:
            for job in [j for j in self._jobs.values() if j.status in _FINISHED]:
                if job.path and now - job.finished > self.config.audio_ttl_seconds:
                    job.path.unlink(missing_ok=True)
                    job.path = None
                if now - job.finished > max(self.config.job_ttl_seconds, self.config.audio_ttl_seconds):
                    del self._jobs[job.id]

    def _clean_forever(self) -> None:
        while not self._stopping:
            time.sleep(15)
            try:
                self.clean()
            except OSError as exc:
                logger.warning("cleanup failed: %s", type(exc).__name__)


def _describe(exc: BaseException) -> str:
    """Error type and code line. The message is left out: it can hold text or a path."""
    if isinstance(exc, SetupError):
        return str(exc)
    tb = exc.__traceback__
    while tb is not None and tb.tb_next is not None:
        tb = tb.tb_next
    where = f"{Path(tb.tb_frame.f_code.co_filename).name}:{tb.tb_lineno}" if tb else "?"
    return f"{type(exc).__name__} at {where}"
