"""Limits, usage records and job states (mock mode)."""

import json
import threading
import time

import numpy as np
import pytest

from tests.test_studio_api import _finish, _signed_in, env  # noqa: F401
from voxcpm import metering
from voxcpm.jobs import JobManager
from voxcpm.service import ProviderError, set_provider
from voxcpm.service import config as config_mod
from voxcpm.service.providers import MockTTSProvider

FIELDS = {
    "user_id",
    "job_id",
    "status",
    "error_code",
    "audio_seconds",
    "request_seconds",
    "provider",
    "model_version",
    "created_at",
    "completed_at",
}
SPEECH = {"text": "my private sentence", "voice": "warm-woman"}


class CountingProvider(MockTTSProvider):
    calls = 0

    def synthesize(self, req):
        CountingProvider.calls += 1
        if "explode" in req.text:
            raise ProviderError("gpu_worker_unavailable", "The voice engine is not available right now.", 503)
        return super().synthesize(req)


@pytest.fixture()
def counting(env):  # noqa: F811
    CountingProvider.calls = 0
    provider = CountingProvider()
    provider.load()
    set_provider(provider)
    return env


def _set(monkeypatch, **values):
    for k, v in values.items():
        monkeypatch.setenv(k, str(v))
    config_mod.reset_config()


def _rows(meter):
    return [json.loads(x) for f in meter.base_dir.glob("*.jsonl") for x in f.read_text().splitlines()]


def test_records_have_the_agreed_fields_and_nothing_private(counting, meter):
    app, keys, _ = counting
    key = keys.create("A")
    c = _signed_in(app, key)
    job = _finish(c, c.post("/api/studio/speech", json=SPEECH))
    assert c.post("/api/tts", json={"text": "my private sentence"}).status_code == 200
    rows = _rows(meter)
    assert [r["status"] for r in rows] == ["completed", "completed"] and rows[0]["job_id"] == job["id"]
    for r in rows:
        assert set(r) == FIELDS
        assert r["user_id"] == key.id and r["provider"] == "mock" and r["audio_seconds"] > 0
        assert r["completed_at"] >= r["created_at"]
    assert "private" not in json.dumps(rows) and key.key not in json.dumps(rows)


def test_monthly_limit_stops_requests_before_the_provider(counting, monkeypatch, meter):
    app, keys, _ = counting
    a, b = _signed_in(app, keys.create("A")), _signed_in(app, keys.create("B"))
    _set(monkeypatch, MONTHLY_AUDIO_SECONDS=2)
    assert a.post("/api/tts", json={"text": "x" * 20}).status_code == 200
    made = CountingProvider.calls
    for path, body in (
        ("/api/tts", {"text": "x" * 20}),
        ("/api/studio/speech", {**SPEECH, "text": "x" * 20}),
        ("/api/generate-script", {"script": "[D] " + "x" * 20, "character_profiles": {}}),
    ):
        r = a.post(path, json=body)
        assert (r.status_code, r.json()["error"]["code"]) == (429, "monthly_limit")
    assert CountingProvider.calls == made
    assert b.post("/api/tts", json={"text": "x" * 20}).status_code == 200  # counted per customer
    assert a.get("/api/studio/usage").json()["limits"]["used_seconds"] == pytest.approx(1.2)


def test_monthly_total_survives_a_restart(meter):
    t = meter.open("u", 10)
    t.add(12.5, "mock", "mock")
    t.close("completed")
    assert metering.Meter(meter.base_dir).used_this_month("u") == 12.5


def test_long_audio_is_refused_before_the_provider(counting, monkeypatch):
    app, keys, _ = counting
    c = _signed_in(app, keys.create("A"))
    _set(monkeypatch, MAX_AUDIO_SECONDS=5)
    r = c.post("/api/tts", json={"text": "x" * 200})
    assert (r.status_code, r.json()["error"]["code"]) == (400, "text_too_long")
    assert CountingProvider.calls == 0


def test_worker_text_limit_applies_only_to_the_worker(monkeypatch):
    _set(monkeypatch, TTS_MOCK_MODE="false", TTS_BACKEND="remote", MAX_TEXT_LENGTH=500, GPU_WORKER_MAX_TEXT_LENGTH=50)
    assert config_mod.TTSConfig().text_limit() == 50
    monkeypatch.setenv("TTS_MOCK_MODE", "true")
    assert config_mod.TTSConfig().text_limit() == 500


def test_provider_failure_is_reported_everywhere(counting, meter):
    app, keys, _ = counting
    c = _signed_in(app, keys.create("A"))
    r = c.post("/api/tts", json={"text": "explode"})
    assert (r.status_code, r.json()["error"]["code"]) == (503, "gpu_worker_unavailable")
    r = c.post("/api/generate-script", json={"script": "[D] fine\n[D] explode", "character_profiles": {}})
    assert (r.status_code, r.json()["error"]["code"]) == (503, "gpu_worker_unavailable")
    job = _finish(c, c.post("/api/studio/speech", json={**SPEECH, "text": "explode"}))
    assert (job["status"], job["error_code"]) == ("failed", "gpu_worker_unavailable") and job["result"] is None
    assert [x["status"] for x in _rows(meter)] == ["failed"] * 3
    assert c.get("/api/studio/history").json()["items"] == []


def test_rejected_requests_are_not_usage(counting, meter):
    app, keys, _ = counting
    c = _signed_in(app, keys.create("A"))
    assert c.post("/api/tts", json={"text": " "}).status_code == 400
    assert c.post("/api/tts", json={"text": "x" * 501}).status_code == 400
    assert c.post("/api/tts", json={"text": "x", "voice": "nobody"}).status_code == 404
    assert (
        c.post("/api/generate-script", json={"script": "[D] hi", "character_profiles": {"D": "nope"}}).status_code
        == 404
    )
    assert _rows(meter) == [] and CountingProvider.calls == 0


def test_jobs_per_user_cancel_and_concurrency(monkeypatch, meter):
    _set(monkeypatch, MAX_JOBS_PER_USER=2, MAX_CONCURRENT_JOBS=2)
    manager, release, running = JobManager(), threading.Event(), []

    def work(job):
        running.append(job.id)
        release.wait(5)
        job.step(1)
        return "ok"

    first, second = manager.submit("a", 1, work), manager.submit("a", 1, work)
    with pytest.raises(Exception) as e:
        manager.submit("a", 1, work)
    assert e.value.code == "busy"
    waiting = manager.submit("b", 1, work)
    for _ in range(200):
        if len(running) == 2:
            break
        time.sleep(0.01)
    assert len(running) == 2 and waiting.status == "queued"
    manager.cancel(waiting)
    manager.cancel(second)
    assert waiting.status == "cancelled"
    release.set()
    for _ in range(200):
        if first.status == "completed" and second.status == "cancelled":
            break
        time.sleep(0.01)
    assert (first.status, second.status) == ("completed", "cancelled")
    assert sorted(r["status"] for r in _rows(meter)) == ["cancelled", "cancelled", "completed"]
    manager.submit("a", 1, lambda job: np.zeros(1))  # the places are free again


def test_extreme_settings_are_capped(counting, monkeypatch):
    import api

    syn = api._prepare(api.GenerateRequest(text="hi", inference_timesteps=100000, cfg_value=9999))
    assert (syn.inference_timesteps, syn.cfg_value) == (50, 10.0)
