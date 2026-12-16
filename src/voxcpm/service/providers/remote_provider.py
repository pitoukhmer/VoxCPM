"""Remote GPU provider: sends synthesis jobs to a separate GPU worker over HTTPS.

Implements docs/gpu-worker-contract.md. It never falls back to mock audio: any
problem with the worker becomes a ``ProviderError`` the caller can show. The
worker address and key stay on the server and are never put in messages or logs.
"""

from __future__ import annotations

import base64
import hashlib
import io
import logging
import threading
import time
import uuid
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

from ..config import TTSConfig, get_config
from .base import ProviderError, ProviderHealth, SynthesisRequest, SynthesisResult, TTSProvider

logger = logging.getLogger(__name__)

CONTRACT_VERSION = "1"
_RETRY_STATUS = {429, 502, 503, 504}
_MAX_TRIES = 3
_HEALTH_CACHE_SECONDS = 60.0
# 48 kHz 16-bit mono is 96 kB per second; anything far above the limit is not our audio.
_MAX_BYTES_PER_SECOND = 400_000
# Worker error codes the customer can act on. Everything else becomes "gpu_worker_failed".
_REQUEST_ERRORS = {
    "invalid_request": "The voice engine could not use this request.",
    "text_too_long": "This text is too long for the voice engine.",
    "audio_too_long": "This would make a recording longer than allowed.",
    "invalid_reference_audio": "The voice engine could not use this voice's recording.",
    "unsupported_language": "The voice engine does not support this language.",
}


def _unavailable() -> ProviderError:
    return ProviderError(
        "gpu_worker_unavailable", "The voice engine is not available right now. Please try again.", 503
    )


def _bad_answer() -> ProviderError:
    return ProviderError("gpu_worker_bad_response", "The voice engine returned audio we could not use.", 502)


def _failed() -> ProviderError:
    return ProviderError("gpu_worker_failed", "The voice engine could not make this audio. Please try again.", 502)


def check_worker_url(url: str) -> str:
    """The key and voice recordings travel over this connection, so it must be encrypted."""
    parts = urlsplit(url)
    local = parts.hostname in {"localhost", "127.0.0.1", "::1"}
    if not parts.hostname or parts.username or not (parts.scheme == "https" or (parts.scheme == "http" and local)):
        raise ValueError("GPU_WORKER_URL must be an https:// address without a user name or password in it.")
    return url.rstrip("/")


class RemoteGPUProvider(TTSProvider):
    name = "remote"

    def __init__(self, config: Optional[TTSConfig] = None, transport: Any = None, poll_seconds: float = 1.0) -> None:
        cfg = config or get_config()
        self._configured = bool(cfg.gpu_worker_url and cfg.gpu_worker_api_key)
        self._base = check_worker_url(cfg.gpu_worker_url) if cfg.gpu_worker_url else ""
        self._key = cfg.gpu_worker_api_key
        self._timeout = max(1.0, cfg.gpu_worker_timeout_seconds)
        self._max_audio_seconds = cfg.max_worker_seconds()
        self._slots = threading.BoundedSemaphore(max(1, cfg.gpu_worker_max_concurrency))
        self._transport = transport  # tests only
        self._poll_seconds = poll_seconds
        self._model_version = "unknown"
        self._client: Any = None
        self._health: Optional[ProviderHealth] = None
        self._health_at = 0.0
        self._health_lock = threading.Lock()

    def load(self) -> None:
        if not self._configured or self._client is not None:
            return
        import httpx

        # Redirects stay off: following one could hand the key to another host.
        self._client = httpx.Client(
            base_url=self._base,
            headers={"Authorization": f"Bearer {self._key}", "X-Contract-Version": CONTRACT_VERSION},
            timeout=httpx.Timeout(30.0, connect=10.0),
            follow_redirects=False,
            transport=self._transport,
        )

    @property
    def is_ready(self) -> bool:
        """Configured. Whether the worker answers is reported by health()."""
        return self._client is not None

    @property
    def sample_rate(self) -> int:
        return 48000

    @property
    def device(self) -> str:
        return "remote-gpu"

    @property
    def model_version(self) -> str:
        return self._model_version

    # ── HTTP ──────────────────────────────────────────────────────────────

    def _call(self, method: str, path: str, deadline: float, **kwargs: Any) -> Any:
        """One worker call, retried for short outages. Safe because job ids make every call idempotent."""
        import httpx

        for attempt in range(1, _MAX_TRIES + 1):
            left = deadline - time.monotonic()
            if left <= 0:
                raise self._timed_out()
            status = None
            try:
                res = self._client.request(method, path, timeout=min(30.0, left), **kwargs)
                status = res.status_code
                if status not in _RETRY_STATUS:
                    return res
            except httpx.HTTPError as exc:
                logger.warning("gpu worker call failed: %s (try %d)", type(exc).__name__, attempt)
            if attempt < _MAX_TRIES:
                time.sleep(min(self._poll_seconds * 2 ** (attempt - 1), max(0.0, deadline - time.monotonic())))
        logger.error("gpu worker unavailable after %d tries (last status %s)", _MAX_TRIES, status)
        raise _unavailable()

    @staticmethod
    def _timed_out() -> ProviderError:
        return ProviderError("gpu_worker_timeout", "The voice engine took too long. Please try a shorter text.", 504)

    @staticmethod
    def _error(body: Any) -> ProviderError:
        code = str((body.get("error") or {}).get("code", "")) if isinstance(body, dict) else ""
        if code in _REQUEST_ERRORS:
            return ProviderError(code, _REQUEST_ERRORS[code], 400)
        return _failed()

    def _json(self, res: Any) -> Dict[str, Any]:
        try:
            body = res.json()
        except ValueError:
            body = None
        if res.status_code in (401, 403):
            # An operator problem, never the customer's key.
            logger.error("gpu worker rejected GPU_WORKER_API_KEY (status %s)", res.status_code)
            raise _unavailable()
        if res.status_code >= 400:
            raise self._error(body)
        if res.status_code >= 300 or not isinstance(body, dict):
            raise _bad_answer()
        return body

    def _cancel(self, job_id: str) -> None:
        try:
            self._client.request("DELETE", f"/v1/jobs/{job_id}", timeout=5.0)
        except Exception as exc:
            logger.warning("gpu worker cancel failed: %s", type(exc).__name__)

    # ── Synthesis ─────────────────────────────────────────────────────────

    def _payload(self, req: SynthesisRequest, job_id: str) -> Dict[str, Any]:
        reference = None
        if req.reference_wav_path:
            with open(req.reference_wav_path, "rb") as f:
                data = f.read()
            # The file itself is sent, never its path on this server.
            reference = {
                "encoding": "base64",
                "sha256": hashlib.sha256(data).hexdigest(),
                "data": base64.b64encode(data).decode("ascii"),
            }
        return {
            "contract_version": CONTRACT_VERSION,
            "job_id": job_id,
            "text": req.text,
            "language": req.language,
            "voice": {
                "instruction": req.control_instruction,
                "seed": req.seed,
                "reference_audio": reference,
                "reference_text": req.prompt_text or None,
            },
            "options": {
                "cfg_value": req.cfg_value,
                "inference_timesteps": int(req.inference_timesteps),
                "denoise": bool(req.denoise),
            },
            "output_format": "wav",
            "max_audio_seconds": self._max_audio_seconds or None,
        }

    def synthesize(self, req: SynthesisRequest) -> SynthesisResult:
        if self._client is None:
            raise ProviderError("gpu_worker_not_configured", "The voice engine is not connected yet.", 503)
        deadline = time.monotonic() + self._timeout
        while not self._slots.acquire(timeout=0.5):
            if req.check_cancel:
                req.check_cancel()
            if time.monotonic() >= deadline:
                raise ProviderError("busy", "Other audio is still being made. Please wait for it to finish.", 503)
        try:
            return self._run(req)
        finally:
            self._slots.release()

    def _run(self, req: SynthesisRequest) -> SynthesisResult:
        deadline = time.monotonic() + self._timeout
        job_id = req.job_id or uuid.uuid4().hex
        payload = self._payload(req, job_id)
        finished = False
        try:
            body = self._json(
                self._call("POST", "/v1/jobs", deadline, json=payload, headers={"Idempotency-Key": job_id})
            )
            while body.get("status") in ("queued", "running"):
                if req.check_cancel:
                    req.check_cancel()
                if time.monotonic() >= deadline:
                    raise self._timed_out()
                time.sleep(self._poll_seconds)
                body = self._json(self._call("GET", f"/v1/jobs/{job_id}", deadline))
            finished = True
            if body.get("status") != "completed":
                logger.error("gpu worker job %s ended as %s", job_id, str(body.get("status"))[:20])
                raise self._error(body)
            return self._fetch(body, job_id, req, deadline)
        finally:
            # Timeouts, cancellation and lost connections must not leave a paid GPU working.
            if not finished:
                self._cancel(job_id)

    def _fetch(self, body: Dict[str, Any], job_id: str, req: SynthesisRequest, deadline: float) -> SynthesisResult:
        import soundfile as sf

        res = self._call("GET", f"/v1/jobs/{job_id}/audio", deadline)
        if res.status_code != 200:
            raise _bad_answer()
        data = res.content
        limit = self._max_audio_seconds
        info = body.get("audio") if isinstance(body.get("audio"), dict) else {}
        if not data or (limit and len(data) > (limit + 5) * _MAX_BYTES_PER_SECOND):
            raise _bad_answer()
        if hashlib.sha256(data).hexdigest() != info.get("sha256"):
            logger.error("gpu worker job %s audio checksum does not match", job_id)
            raise _bad_answer()
        try:
            audio, rate = sf.read(io.BytesIO(data), dtype="float32")
        except Exception as exc:
            raise _bad_answer() from exc
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if not len(audio):
            raise _bad_answer()
        seconds = len(audio) / float(rate)
        if limit and seconds > limit + 1:
            raise ProviderError("audio_too_long", _REQUEST_ERRORS["audio_too_long"], 400)
        self._model_version = str(body.get("model_version") or "unknown")[:80]
        seed = body.get("seed")
        return SynthesisResult(
            sample_rate=int(rate),
            audio=audio,
            seed=seed if isinstance(seed, int) else req.seed,
            provider=self.name,
            device=self.device,
            duration_s=round(seconds, 3),
            model_version=self._model_version,
        )

    # ── Health ────────────────────────────────────────────────────────────

    def health(self) -> ProviderHealth:
        """Cached, because /ready is public and asking a sleeping GPU can start (and bill) it."""
        with self._health_lock:
            if self._health is None or time.monotonic() - self._health_at > _HEALTH_CACHE_SECONDS:
                self._health, self._health_at = self._check(), time.monotonic()
            return self._health

    def _check(self) -> ProviderHealth:
        def answer(ready: bool, detail: str = "") -> ProviderHealth:
            return ProviderHealth(
                name=self.name, ready=ready, device=self.device, model=self._model_version, detail=detail
            )

        if self._client is None:
            return answer(False, "GPU worker is not configured")
        try:
            res = self._client.request("GET", "/ready", timeout=5.0)
            body = res.json() if res.status_code == 200 else {}
        except Exception as exc:
            logger.warning("gpu worker readiness check failed: %s", type(exc).__name__)
            return answer(False, "GPU worker did not answer")
        if not isinstance(body, dict) or body.get("ready") is not True:
            return answer(False, "GPU worker is not ready")
        if str(body.get("contract_version")) != CONTRACT_VERSION:
            return answer(False, "GPU worker uses a different contract version")
        self._model_version = str(body.get("model_version") or "unknown")[:80]
        return answer(True)


__all__ = ["RemoteGPUProvider", "CONTRACT_VERSION", "check_worker_url"]
