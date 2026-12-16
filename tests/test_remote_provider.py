"""Remote GPU provider against a fake worker. No network and no real GPU is used."""

import base64
import hashlib
import io
import json

import httpx
import numpy as np
import pytest
import soundfile as sf

from voxcpm.jobs import JobCancelled
from voxcpm.service.config import TTSConfig
from voxcpm.service.providers import MockTTSProvider, ProviderError, RemoteGPUProvider, build_provider
from voxcpm.service.providers.base import SynthesisRequest

KEY = "placeholder-worker-key"
URL = "https://gpu-worker.example.com"


def _wav(seconds=1.0, rate=48000):
    buf = io.BytesIO()
    sf.write(buf, 0.1 * np.ones(int(seconds * rate), dtype=np.float32), rate, format="WAV")
    return buf.getvalue()


class FakeWorker:
    def __init__(self, audio=None, polls=1, **final):
        self.audio = _wav() if audio is None else audio
        self.polls, self.final = polls, final
        self.calls, self.jobs, self.fail_first = [], {}, 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append((request.method, path))
        if request.headers.get("authorization") != f"Bearer {KEY}":
            return httpx.Response(401, json={"error": {"code": "unauthorized"}})
        if self.fail_first > 0:
            self.fail_first -= 1
            return httpx.Response(503)
        if path == "/ready":
            return httpx.Response(200, json={"ready": True, "contract_version": "1", "model_version": "m-1"})
        if request.method == "POST":
            body = json.loads(request.content)
            assert request.headers["idempotency-key"] == body["job_id"]
            self.jobs[body["job_id"]] = body
            return httpx.Response(202, json={"job_id": body["job_id"], "status": "queued"})
        if request.method == "DELETE":
            return httpx.Response(200, json={"status": "cancelled"})
        if path.endswith("/audio"):
            return httpx.Response(200, content=self.audio)
        if self.polls > 0:
            self.polls -= 1
            return httpx.Response(200, json={"status": "running"})
        done = {
            "status": "completed",
            "model_version": "m-1",
            "seed": 7,
            "audio": {"sha256": hashlib.sha256(self.audio).hexdigest()},
        }
        return httpx.Response(200, json={**done, **self.final})


def _provider(monkeypatch, worker, **env):
    for name, value in {"GPU_WORKER_URL": URL, "GPU_WORKER_API_KEY": KEY, **env}.items():
        monkeypatch.setenv(name, value)
    p = RemoteGPUProvider(TTSConfig(), transport=httpx.MockTransport(worker), poll_seconds=0.001)
    p.load()
    return p


def _error(provider, **kwargs):
    with pytest.raises(ProviderError) as e:
        provider.synthesize(SynthesisRequest(text="hello", **kwargs))
    assert KEY not in e.value.message and "example.com" not in e.value.message
    return e.value


def test_makes_audio_and_reports_model_version(monkeypatch):
    worker = FakeWorker()
    res = _provider(monkeypatch, worker).synthesize(SynthesisRequest(text="សួស្តី", job_id="job1-1", language="km"))
    assert (res.provider, res.model_version, res.seed, res.sample_rate) == ("remote", "m-1", 7, 48000)
    assert res.duration_s == 1.0
    assert worker.jobs["job1-1"]["text"] == "សួស្តី" and worker.jobs["job1-1"]["language"] == "km"
    assert ("DELETE", "/v1/jobs/job1-1") not in worker.calls


def test_reference_audio_is_sent_without_its_path(monkeypatch, tmp_path):
    ref = tmp_path / "reference.wav"
    ref.write_bytes(_wav(0.2))
    worker = FakeWorker()
    _provider(monkeypatch, worker).synthesize(SynthesisRequest(text="hi", job_id="j", reference_wav_path=str(ref)))
    sent = worker.jobs["j"]["voice"]["reference_audio"]
    assert base64.b64decode(sent["data"]) == ref.read_bytes()
    assert str(tmp_path) not in json.dumps(worker.jobs["j"])


def test_short_outage_is_retried_with_the_same_job_id(monkeypatch):
    worker = FakeWorker()
    worker.fail_first = 2
    _provider(monkeypatch, worker).synthesize(SynthesisRequest(text="hi", job_id="same"))
    assert worker.calls[:3] == [("POST", "/v1/jobs")] * 3 and list(worker.jobs) == ["same"]


def test_failures_are_errors_never_mock_audio(monkeypatch):
    def offline(request):
        raise httpx.ConnectError("no route to 10.0.0.9")

    assert _error(_provider(monkeypatch, offline)).code == "gpu_worker_unavailable"
    failed = FakeWorker(status="failed", error={"code": "oom", "message": "CUDA /srv/x"})
    err = _error(_provider(monkeypatch, failed))
    assert err.code == "gpu_worker_failed" and "/srv" not in err.message
    assert _error(_provider(monkeypatch, FakeWorker(audio=b"not audio"))).code == "gpu_worker_bad_response"
    assert _error(_provider(monkeypatch, FakeWorker(status="lost"))).code == "gpu_worker_failed"


def test_wrong_checksum_is_refused(monkeypatch):
    worker = FakeWorker()
    worker.final = {"audio": {"sha256": "0" * 64}}
    assert _error(_provider(monkeypatch, worker)).code == "gpu_worker_bad_response"


def test_wrong_worker_key_is_not_reported_as_the_customers_key(monkeypatch):
    p = _provider(monkeypatch, FakeWorker(), GPU_WORKER_API_KEY="wrong")
    err = _error(p)
    assert (err.code, err.http_status) == ("gpu_worker_unavailable", 503)


def test_redirects_are_not_followed(monkeypatch):
    hosts = []

    def worker(request):
        hosts.append(request.url.host)
        return httpx.Response(302, headers={"location": "https://elsewhere.example.net/"})

    assert _error(_provider(monkeypatch, worker)).code == "gpu_worker_bad_response"
    assert set(hosts) == {"gpu-worker.example.com"}


def test_timeout_cancels_the_worker_job(monkeypatch):
    worker = FakeWorker(polls=10**6)
    err = _error(_provider(monkeypatch, worker, GPU_WORKER_TIMEOUT_SECONDS="1"), job_id="slow")
    assert (err.code, err.http_status) == ("gpu_worker_timeout", 504)
    assert worker.calls[-1] == ("DELETE", "/v1/jobs/slow")


def test_customer_cancel_reaches_the_worker(monkeypatch):
    worker = FakeWorker(polls=10**6)

    def stop():
        raise JobCancelled()

    with pytest.raises(JobCancelled):
        _provider(monkeypatch, worker).synthesize(SynthesisRequest(text="hi", job_id="c", check_cancel=stop))
    assert worker.calls[-1] == ("DELETE", "/v1/jobs/c")


def test_audio_over_the_limit_is_refused(monkeypatch):
    p = _provider(monkeypatch, FakeWorker(audio=_wav(5)), GPU_WORKER_MAX_AUDIO_SECONDS="2")
    assert _error(p).code == "audio_too_long"


def test_health_is_cached_and_honest(monkeypatch):
    worker = FakeWorker()
    p = _provider(monkeypatch, worker)
    assert p.health().ready and p.health().model == "m-1"
    assert worker.calls == [("GET", "/ready")]
    assert not _provider(monkeypatch, lambda r: httpx.Response(503)).health().ready


def test_not_active_without_an_address(monkeypatch):
    monkeypatch.delenv("TTS_MOCK_MODE", raising=False)
    monkeypatch.delenv("GPU_WORKER_URL", raising=False)
    monkeypatch.setenv("TTS_BACKEND", "remote")
    p = build_provider(TTSConfig())
    p.load()
    assert isinstance(p, RemoteGPUProvider) and not p.is_ready and not p.health().ready
    assert _error(p).code == "gpu_worker_not_configured"


def test_mock_mode_always_wins(monkeypatch):
    monkeypatch.setenv("TTS_MOCK_MODE", "true")
    monkeypatch.setenv("TTS_BACKEND", "remote")
    monkeypatch.setenv("GPU_WORKER_URL", URL)
    assert isinstance(build_provider(TTSConfig()), MockTTSProvider)


@pytest.mark.parametrize("url", ["http://gpu-worker.example.com", "https://user:pw@gpu-worker.example.com", "ftp://x"])
def test_unsafe_address_is_refused(monkeypatch, url):
    with pytest.raises(ValueError) as e:
        _provider(monkeypatch, FakeWorker(), GPU_WORKER_URL=url)
    assert url not in str(e.value)


def test_worker_settings_stay_out_of_summaries(monkeypatch):
    monkeypatch.setenv("GPU_WORKER_URL", URL)
    monkeypatch.setenv("GPU_WORKER_API_KEY", KEY)
    cfg = TTSConfig()
    shown = f"{cfg!r} {cfg.as_dict()} {cfg.safe_summary()}"
    assert KEY not in shown and "example.com" not in f"{cfg.as_dict()} {cfg.safe_summary()}"
