"""The GPU worker's settings, security, validation and job life, with a pretend model."""

import hashlib
import io
import json
import logging
import math

import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from gpu_worker import __main__ as entry
from gpu_worker.app import create_app
from gpu_worker.config import ConfigError, load_config
from gpu_worker.engine import MockEngine
from gpu_worker.jobs import _describe
from tests.gpu_worker_helpers import (
    AUTH,
    TOKEN,
    SlowEngine,
    job,
    make_config,
    recording,
    reference,
    wait_for,
    wait_status,
)


@pytest.fixture
def start(tmp_path):
    """Start a worker in this process. Returns (client, runner)."""
    clients = []

    def _start(engine=None, ready=True, **changes):
        app = create_app(make_config(tmp_path, **changes), engine or MockEngine())
        client = TestClient(app, headers=AUTH)
        client.__enter__()
        clients.append(client)
        if ready:
            wait_for(lambda: app.state.runner.ready)
        return client, app.state.runner

    yield _start
    for client in clients:
        client.__exit__(None, None, None)


def code(res):
    return res.json()["error"]["code"]


# ── Settings ─────────────────────────────────────────────────────────────────


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in list(__import__("os").environ):
        if name.startswith("WORKER_") or name in {"VOXCPM_MODEL", "VOXCPM_DEVICE"}:
            monkeypatch.delenv(name)
    monkeypatch.setenv("WORKER_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("WORKER_OUTPUT_DIR", str(tmp_path))
    monkeypatch.setenv("VOXCPM_MODEL", str(tmp_path))
    return monkeypatch


def test_default_settings_are_the_safe_ones(env):
    cfg = load_config()
    assert (cfg.mode, cfg.device, cfg.bind_host, cfg.bind_port) == ("real", "cuda", "127.0.0.1", 9100)
    assert (cfg.max_concurrency, cfg.timeout_seconds) == (1, 120)
    assert TOKEN not in repr(cfg)


@pytest.mark.parametrize(
    "name,value",
    [
        ("WORKER_AUTH_TOKEN", ""),
        ("WORKER_AUTH_TOKEN", "short"),
        ("WORKER_AUTH_TOKEN", "REPLACE_WITH_A_LONG_RANDOM_VALUE_PLEASE"),
        ("WORKER_AUTH_TOKEN", "# at least 32 random characters; the same value"),
        ("WORKER_OUTPUT_DIR", ""),
        ("VOXCPM_MODEL", ""),
        ("WORKER_MODE", "fast"),
        ("WORKER_MAX_CONCURRENCY", "2"),
        ("WORKER_TIMEOUT_SECONDS", "nan"),
        ("WORKER_BIND_PORT", "99999"),
        ("WORKER_BIND_HOST", "0.0.0.0"),
        ("WORKER_BIND_HOST", "117.0.0.1"),
    ],
)
def test_unsafe_settings_stop_the_worker(env, capsys, name, value):
    env.setenv(name, value)
    with pytest.raises(ConfigError):
        load_config()
    env.setattr("sys.argv", ["gpu_worker"])
    assert entry.main() == 2
    shown = capsys.readouterr()
    assert "not started" in shown.err
    if name == "WORKER_AUTH_TOKEN" and value:
        assert value not in shown.err + shown.out


def test_example_file_has_no_values_for_secrets():
    text = open("gpu_worker/.env.example").read()
    for name in ("WORKER_AUTH_TOKEN", "VOXCPM_MODEL", "WORKER_MODEL_DIR", "WORKER_OUTPUT_DIR"):
        assert f"\n{name}=\n" in text


# ── Token ────────────────────────────────────────────────────────────────────

ROUTES = [
    ("GET", "/health"),
    ("GET", "/ready"),
    ("POST", "/v1/jobs"),
    ("GET", "/v1/jobs/job-1"),
    ("GET", "/v1/jobs/job-1/audio"),
    ("DELETE", "/v1/jobs/job-1"),
    ("GET", "/anything"),
]


@pytest.mark.parametrize("method,path", ROUTES)
@pytest.mark.parametrize(
    "header", [None, "", "Bearer", "Bearer ", "Bearer wrong", f"Basic {TOKEN}", TOKEN, f"Bearer {TOKEN}x", "Bearer é"]
)
def test_every_route_needs_the_token(start, method, path, header):
    client, _ = start()
    client.headers.pop("Authorization")
    headers = {} if header is None else {"Authorization": header.encode("utf-8")}
    res = client.request(method, path, headers=headers)
    assert res.status_code == 401 and code(res) == "unauthorized"
    assert TOKEN not in res.text


def test_no_documentation_pages(start):
    client, _ = start()
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_other_contract_versions_are_refused(start):
    client, _ = start()
    assert code(client.get("/ready", headers={"X-Contract-Version": "2"})) == "invalid_request"
    assert code(client.post("/v1/jobs", json=job(contract_version="2"))) == "invalid_request"


# ── Readiness ────────────────────────────────────────────────────────────────


def test_health_and_ready(start):
    client, _ = start()
    assert client.get("/health").json() == {"status": "ok"}
    res = client.get("/ready")
    assert res.status_code == 200
    assert res.json() == {"ready": True, "contract_version": "1", "model_version": "mock", "max_concurrency": 1}


def test_not_ready_when_the_model_does_not_load(start, caplog):
    class Broken(MockEngine):
        def load(self):
            raise RuntimeError("cannot open /secret/models/weights")

    client, runner = start(Broken(), ready=False)
    runner._thread.join(5)
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 503 and client.get("/ready").json()["ready"] is False
    res = client.post("/v1/jobs", json=job())
    assert res.status_code == 503 and code(res) == "not_ready"
    assert "/secret" not in res.text + caplog.text and "RuntimeError" in caplog.text


def test_not_ready_when_a_job_hangs(start, monkeypatch):
    engine = SlowEngine()
    client, runner = start(engine)
    client.post("/v1/jobs", json=job())
    wait_status(client, "job-1", "running")
    monkeypatch.setattr("gpu_worker.jobs._STUCK_SECONDS", -1000)
    assert client.get("/ready").status_code == 503
    engine.release.set()


# ── Input that must be refused ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "body,expected",
    [
        (job(text=""), "invalid_request"),
        (job(text=" \n\t "), "invalid_request"),
        (job(text="a\x00b"), "invalid_request"),
        (job(text="a\x1bb"), "invalid_request"),
        (job(text=5), "invalid_request"),
        (job(text=None), "invalid_request"),
        (job(text="a" * 2001), "text_too_long"),
        (job(language="xx"), "unsupported_language"),
        (job(output_format="mp3"), "invalid_request"),
        (job(max_audio_seconds=-1), "invalid_request"),
        (job(options={"cfg_value": 100}), "invalid_request"),
        (job(options={"inference_timesteps": 100000}), "invalid_request"),
        (job(options={"inference_timesteps": True}), "invalid_request"),
        (job(voice={"seed": -1}), "invalid_request"),
        (job(voice={"reference_text": "words without a recording"}), "invalid_request"),
        # The worker has no voices of its own. Naming one must fail, not use another voice.
        ({**job(), "voice": "sokha"}, "invalid_request"),
        (job(voice={"profile_id": "sokha"}), "invalid_request"),
        (job(voice={"reference_audio": {"path": "/etc/passwd"}}), "invalid_request"),
        (job(voice_profile="sokha"), "invalid_request"),
        (job(output_path="/tmp/x.wav"), "invalid_request"),
        (job(job_id=""), "invalid_request"),
        (job(job_id="../../etc/passwd"), "invalid_request"),
        (job(job_id="a" * 101), "invalid_request"),
        (job(job_id="a\n"), "invalid_request"),
        ([], "invalid_request"),
    ],
)
def test_bad_requests_are_refused(start, body, expected):
    client, runner = start()
    res = client.post("/v1/jobs", json=body)
    assert res.status_code == 400 and code(res) == expected
    assert not runner._jobs
    for private in ("sokha", "passwd", "words without"):
        assert private not in res.text


def test_khmer_word_breaks_are_kept(start):
    # Khmer is typed with invisible zero-width spaces between words. They are text, not bad input.
    client, _ = start()
    assert client.post("/v1/jobs", json=job(text="សួស្តី\u200bកម្ពុជា\nជំរាបសួរ")).status_code == 202


@pytest.mark.parametrize("raw", [b"", b"{", b"\xff\xfe", b"null", b"[" * 100000, b'{"text": "\\ud800"}'])
def test_broken_json_is_refused(start, raw):
    client, _ = start()
    res = client.post("/v1/jobs", content=raw)
    assert res.status_code == 400 and code(res) == "invalid_request"


def test_not_a_number_is_refused(start):
    client, _ = start()
    raw = json.dumps(job(options={"cfg_value": math.nan}))
    assert code(client.post("/v1/jobs", content=raw)) == "invalid_request"


def test_idempotency_key_must_match(start):
    client, _ = start()
    assert code(client.post("/v1/jobs", json=job(), headers={"Idempotency-Key": "other"})) == "invalid_request"


def test_body_size_is_limited_without_trusting_the_header(start):
    client, _ = start(max_reference_mb=0.1)

    def parts():  # no Content-Length is sent
        for _ in range(100):
            yield b"a" * 65536

    res = client.post("/v1/jobs", content=parts())
    assert res.status_code == 413 and code(res) == "invalid_request"


# ── Reference recordings ─────────────────────────────────────────────────────


@pytest.mark.parametrize("fmt,channels", [("WAV", 1), ("WAV", 2), ("FLAC", 1), ("OGG", 1), ("MP3", 2)])
def test_good_recordings_are_accepted(start, fmt, channels):
    client, _ = start()
    body = job(voice={"reference_audio": reference(recording(fmt=fmt, channels=channels)), "reference_text": "hi"})
    assert client.post("/v1/jobs", json=body).status_code == 202
    assert wait_status(client, "job-1", "completed", "failed")["status"] == "completed"


@pytest.mark.parametrize(
    "ref",
    [
        reference(b""),
        reference(b"this is not audio"),
        reference(b"RIFF\x00\x00\x00\x00WAVEfmt "),
        reference(b"#!/bin/sh\necho hi"),
        reference(recording(), data="***"),
        reference(recording(), sha256="0" * 64),
        reference(recording(fmt="AIFF")),
        reference(recording(seconds=61, rate=8000)),
        reference(recording(rate=4000)),
        reference(recording(channels=3)),
        reference(b"a" * 300_000),  # larger than this worker's limit
    ],
)
def test_bad_recordings_are_refused(start, ref):
    client, runner = start(max_reference_mb=2.5 if len(ref["data"]) != 400_000 else 0.25)
    res = client.post("/v1/jobs", json=job(voice={"reference_audio": ref}))
    assert res.status_code == 400 and code(res) == "invalid_reference_audio"
    assert not runner._jobs and not list(runner._tmp.iterdir())


def test_noise_removal_is_refused_when_it_is_not_installed(start):
    client, _ = start()
    body = job(voice={"reference_audio": reference(recording())}, options={"denoise": True})
    assert code(client.post("/v1/jobs", json=body)) == "invalid_request"
    # Without a recording there is nothing to clean, so the flag changes nothing.
    assert client.post("/v1/jobs", json=job(options={"denoise": True})).status_code == 202


def test_recording_is_temporary_and_private(start):
    engine = SlowEngine()
    client, runner = start(engine)
    client.post("/v1/jobs", json=job(voice={"reference_audio": reference(recording())}))
    path = wait_for(lambda: engine.references and engine.references[0])
    assert path.is_file() and runner._tmp in path.parents
    assert path.parent.stat().st_mode & 0o077 == 0
    engine.release.set()
    wait_status(client, "job-1", "completed")
    assert not list(runner._tmp.iterdir())
    assert runner._jobs["job-1"].work is None


# ── Life of a job ────────────────────────────────────────────────────────────


def test_job_from_start_to_audio(start):
    client, runner = start()
    res = client.post("/v1/jobs", json=job(voice={"seed": 7}), headers={"Idempotency-Key": "job-1"})
    assert res.status_code == 202 and res.json()["job_id"] == "job-1"
    body = wait_status(client, "job-1", "completed")
    assert set(body) == {"job_id", "status", "model_version", "seed", "audio", "error"}
    assert body["seed"] == 7 and body["error"] is None and body["model_version"] == "mock"
    res = client.get("/v1/jobs/job-1/audio")
    assert res.headers["content-type"] == "audio/wav" and res.headers["cache-control"] == "no-store"
    assert hashlib.sha256(res.content).hexdigest() == body["audio"]["sha256"]
    info = sf.info(io.BytesIO(res.content))
    assert (info.format, info.subtype, info.channels, info.samplerate) == ("WAV", "PCM_16", 1, 48000)
    assert info.duration == pytest.approx(body["audio"]["duration_seconds"], abs=0.01)
    files = list(runner._dir.glob("*.wav"))
    assert len(files) == 1 and files[0].stat().st_mode & 0o077 == 0
    assert "job-1" not in files[0].name and str(runner._dir) not in json.dumps(body)


def test_same_job_is_never_made_twice(start):
    engine = SlowEngine()
    client, _ = start(engine)
    for _ in range(3):
        assert client.post("/v1/jobs", json=job()).status_code == 202
    engine.release.set()
    wait_status(client, "job-1", "completed")
    assert client.post("/v1/jobs", json=job()).json()["status"] == "completed"
    assert engine.runs == 1


def test_one_job_at_a_time_and_busy_when_full(start):
    engine = SlowEngine()
    client, _ = start(engine)
    client.post("/v1/jobs", json=job("a"))
    wait_status(client, "a", "running")
    assert client.post("/v1/jobs", json=job("b")).json()["status"] == "queued"
    res = client.post("/v1/jobs", json=job("c"))
    assert res.status_code == 429 and code(res) == "busy"
    assert engine.runs == 1
    engine.release.set()
    wait_status(client, "b", "completed")
    assert client.post("/v1/jobs", json=job("c")).status_code == 202  # the refusal was not remembered


def test_unknown_jobs(start):
    client, _ = start()
    for path in ("/v1/jobs/nothing", "/v1/jobs/nothing/audio", "/v1/jobs/..%2f..%2fetc%2fpasswd/audio"):
        res = client.get(path)
        assert res.status_code == 404 and code(res) == "not_found"


def test_no_audio_before_the_job_is_done(start):
    engine = SlowEngine()
    client, _ = start(engine)
    client.post("/v1/jobs", json=job())
    assert client.get("/v1/jobs/job-1/audio").status_code == 404
    engine.release.set()


def test_audio_longer_than_allowed(start):
    client, runner = start()
    client.post("/v1/jobs", json=job(text="long " * 50, max_audio_seconds=1))
    body = wait_status(client, "job-1", "failed")
    assert body["error"]["code"] == "audio_too_long" and body["audio"] is None
    assert not list(runner._dir.glob("*.wav"))


def test_job_that_takes_too_long_is_stopped(start):
    client, _ = start(SlowEngine(), timeout_seconds=0.1)
    client.post("/v1/jobs", json=job())
    assert wait_status(client, "job-1", "failed")["error"]["code"] == "timeout"


def test_model_failure_tells_nothing_private(start, caplog):
    class Failing(MockEngine):
        def generate(self, work, reference_path, checkpoint):
            if work.text == "good":
                return super().generate(work, reference_path, checkpoint)
            raise ValueError(f"{work.text} in /secret/path")

    client, _ = start(Failing())
    client.post("/v1/jobs", json=job(text="private words"))
    body = wait_status(client, "job-1", "failed")
    assert body["error"]["code"] == "generation_failed"
    for private in ("private words", "/secret"):
        assert private not in json.dumps(body) + caplog.text
    client.post("/v1/jobs", json=job("job-2", text="good"))  # and the worker carries on
    wait_status(client, "job-2", "completed")


def test_out_of_memory_has_its_own_code(start):
    class OutOfMemoryError(RuntimeError):
        pass

    class Full(MockEngine):
        def generate(self, *_):
            raise OutOfMemoryError("CUDA out of memory")

    client, _ = start(Full())
    client.post("/v1/jobs", json=job())
    assert wait_status(client, "job-1", "failed")["error"]["code"] == "out_of_memory"


# ── Cancelling ───────────────────────────────────────────────────────────────


def test_cancel_running_job(start):
    engine = SlowEngine()
    client, runner = start(engine)
    client.post("/v1/jobs", json=job(voice={"reference_audio": reference(recording())}))
    wait_status(client, "job-1", "running")
    assert client.delete("/v1/jobs/job-1").status_code == 200
    body = wait_status(client, "job-1", "cancelled")
    assert body["audio"] is None and not list(runner._dir.glob("*.wav")) and not list(runner._tmp.iterdir())
    engine.release.set()
    client.post("/v1/jobs", json=job("job-2"))  # the GPU is free again
    wait_status(client, "job-2", "completed")


def test_cancel_waiting_job(start):
    engine = SlowEngine()
    client, _ = start(engine)
    client.post("/v1/jobs", json=job("a"))
    wait_status(client, "a", "running")
    client.post("/v1/jobs", json=job("b"))
    assert client.delete("/v1/jobs/b").json()["status"] == "cancelled"
    engine.release.set()
    wait_status(client, "a", "completed")
    assert engine.runs == 1


def test_cancel_finished_and_unknown_jobs(start):
    client, _ = start()
    client.post("/v1/jobs", json=job())
    wait_status(client, "job-1", "completed")
    res = client.delete("/v1/jobs/job-1")
    assert res.status_code == 200 and res.json()["status"] == "completed"
    res = client.delete("/v1/jobs/late")
    assert res.status_code == 200 and res.json()["status"] == "cancelled"
    # A request that arrives after its own cancellation does not run.
    assert client.post("/v1/jobs", json=job("late")).json()["status"] == "cancelled"


# ── Cleaning up, stopping, logging ───────────────────────────────────────────


def test_audio_is_deleted_before_the_job_is_forgotten(start):
    client, runner = start()
    client.post("/v1/jobs", json=job())
    wait_status(client, "job-1", "completed")
    runner._jobs["job-1"].finished -= 601  # 10 minutes: the contract says the audio must still be there
    runner.clean()
    assert client.get("/v1/jobs/job-1/audio").status_code == 200
    runner._jobs["job-1"].finished -= 400
    runner.clean()
    assert client.get("/v1/jobs/job-1/audio").status_code == 404
    assert not list(runner._dir.glob("*.wav"))
    assert client.post("/v1/jobs", json=job()).json()["status"] == "completed"  # still remembered
    runner._jobs["job-1"].finished -= 3600
    runner.clean()
    assert client.get("/v1/jobs/job-1").status_code == 404


def test_stopping_ends_the_job_and_removes_files(tmp_path):
    engine = SlowEngine()
    app = create_app(make_config(tmp_path), engine)
    out = tmp_path / "out"
    (out / "tmp").mkdir(parents=True)
    (out / "tmp" / "old-recording.wav").write_bytes(b"x")
    (out / "job_old.wav").write_bytes(b"x")
    (out / "someone-elses.wav").write_bytes(b"x")
    with TestClient(app, headers=AUTH) as client:
        wait_for(lambda: app.state.runner.ready)
        assert not (out / "job_old.wav").exists() and not list((out / "tmp").iterdir())
        client.post("/v1/jobs", json=job(voice={"reference_audio": reference(recording())}))
        wait_status(client, "job-1", "running")
    assert engine.closed and not app.state.runner._thread.is_alive()
    assert [p.name for p in out.iterdir()] == ["someone-elses.wav"]


def test_log_has_no_token_text_or_recording(start, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    client, _ = start()
    ref = reference(recording())
    client.post(
        "/v1/jobs", json=job(text="very private words", voice={"reference_audio": ref, "reference_text": "my secret"})
    )
    wait_status(client, "job-1", "completed")
    client.get("/ready", headers={"Authorization": "Bearer guessed-token"})
    wait_for(lambda: "job job-1 completed" in caplog.text)
    out = capfd.readouterr()
    everything = caplog.text + out.out + out.err
    for private in (TOKEN, "guessed-token", "very private words", "my secret", ref["data"][:60], ref["sha256"]):
        assert private not in everything


def test_error_description_has_no_message():
    try:
        open("/no/such/private/file")
    except OSError as exc:
        assert "private" not in _describe(exc) and _describe(exc).startswith("FileNotFoundError at ")
