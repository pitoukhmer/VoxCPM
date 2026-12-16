"""The real KVM 2 client (RemoteGPUProvider) against the real worker, over a local network port."""

import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn

from gpu_worker.app import create_app
from gpu_worker.schema import parse_job
from tests.gpu_worker_helpers import AUTH, TOKEN, SlowEngine, make_config, recording, wait_for
from voxcpm.jobs import JobCancelled
from voxcpm.service.config import TTSConfig
from voxcpm.service.providers import ProviderError, RemoteGPUProvider
from voxcpm.service.providers.base import SynthesisRequest


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def live(tmp_path):
    """Start a worker on a local port. Returns (url, runner)."""
    servers = []

    def _live(engine=None, **changes):
        app = create_app(make_config(tmp_path, **changes), engine)
        port = free_port()
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        servers.append((server, thread))
        wait_for(lambda: server.started and app.state.runner.ready)
        return f"http://127.0.0.1:{port}", app.state.runner

    yield _live
    for server, thread in servers:
        server.should_exit = True
        thread.join(10)


def client(url, key=TOKEN, **changes):
    cfg = TTSConfig(gpu_worker_url=url, gpu_worker_api_key=key, **changes)
    provider = RemoteGPUProvider(cfg, poll_seconds=0.01)
    provider.load()
    return provider


def test_readiness(live):
    url, _ = live()
    health = client(url).health()
    assert health.ready and health.model == "mock"


def test_wrong_key_is_not_ready_and_makes_nothing(live):
    url, runner = live()
    provider = client(url, key="wrong")
    assert not provider.health().ready
    with pytest.raises(ProviderError) as err:
        provider.synthesize(SynthesisRequest(text="hello"))
    assert err.value.code == "gpu_worker_unavailable" and not runner._jobs


def test_speech(live):
    url, _ = live()
    result = client(url).synthesize(SynthesisRequest(text="សួស្តី", seed=5, job_id="abc-1"))
    assert result.sample_rate == 48000 and len(result.audio) and result.seed == 5
    assert result.provider == "remote" and result.model_version == "mock"


def test_voice_recording_arrives_and_only_the_file_is_sent(live, tmp_path):
    engine = SlowEngine()
    url, _ = live(engine)
    path = tmp_path / "private-name.wav"
    path.write_bytes(recording())
    engine.release.set()
    client(url).synthesize(SynthesisRequest(text="hello", reference_wav_path=str(path), prompt_text="words"))
    assert engine.references[0] is not None and "private-name" not in str(engine.references[0])


def test_customer_mistakes_keep_their_reason(live, tmp_path):
    url, _ = live()
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"not audio")
    cases = [
        (SynthesisRequest(text="a" * 2001), "text_too_long"),
        (SynthesisRequest(text="hello", language="xx"), "unsupported_language"),
        (SynthesisRequest(text="hello", reference_wav_path=str(bad)), "invalid_reference_audio"),
    ]
    for req, expected in cases:
        with pytest.raises(ProviderError) as err:
            client(url).synthesize(req)
        assert (err.value.code, err.value.http_status) == (expected, 400)


def test_too_long_audio(live):
    url, _ = live()
    with pytest.raises(ProviderError) as err:
        client(url, gpu_worker_max_audio_seconds=1).synthesize(SynthesisRequest(text="word " * 60))
    assert err.value.code == "audio_too_long"


def test_cancelling_frees_the_gpu(live):
    engine = SlowEngine()
    url, runner = live(engine)

    def cancel():
        if engine.runs:
            raise JobCancelled()

    with pytest.raises(JobCancelled):
        client(url).synthesize(SynthesisRequest(text="hello", job_id="c-1", check_cancel=cancel))
    wait_for(lambda: runner.known("c-1")["status"] == "cancelled")


def test_client_timeout_frees_the_gpu(live):
    url, runner = live(SlowEngine())
    with pytest.raises(ProviderError) as err:
        client(url, gpu_worker_timeout_seconds=1).synthesize(SynthesisRequest(text="hello", job_id="t-1"))
    assert err.value.code == "gpu_worker_timeout"
    wait_for(lambda: runner.known("t-1")["status"] == "cancelled")


def test_busy_worker_is_reported_as_unavailable(live):
    engine = SlowEngine()
    url, _ = live(engine, max_queue=0)
    threading.Thread(
        target=lambda: client(url).synthesize(SynthesisRequest(text="one", job_id="one")), daemon=True
    ).start()
    wait_for(lambda: engine.runs)
    with pytest.raises(ProviderError) as err:
        client(url).synthesize(SynthesisRequest(text="two", job_id="two"))
    assert err.value.code == "gpu_worker_unavailable"
    engine.release.set()


def test_example_in_the_contract_document_is_accepted(tmp_path):
    text = Path("docs/gpu-worker-contract.md").read_text(encoding="utf-8")
    example = next(b for b in re.findall(r"```json\n(.*?)```", text, re.S) if '"instruction"' in b)
    body = json.loads(example)
    body["voice"]["reference_audio"] = None
    body["voice"]["reference_text"] = None
    job_id, work = parse_job(json.dumps(body).encode(), make_config(tmp_path))
    assert job_id == body["job_id"] and work.text == body["text"]


def test_worker_program_starts_checks_itself_and_stops_cleanly(tmp_path):
    """python -m gpu_worker, the way it runs on a server, in mock mode."""
    port, out = free_port(), tmp_path / "out"
    env = {
        "PATH": os.environ["PATH"],
        "WORKER_MODE": "mock",
        "WORKER_AUTH_TOKEN": TOKEN,
        "WORKER_BIND_PORT": str(port),
        "WORKER_OUTPUT_DIR": str(out),
    }
    command = [sys.executable, "-m", "gpu_worker"]
    assert subprocess.run([*command, "--check"], env=env, timeout=30).returncode == 1  # nothing runs yet
    process = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        url = f"http://127.0.0.1:{port}"
        provider = client(url)

        def answers():
            try:
                return httpx.get(f"{url}/ready", headers=AUTH).status_code == 200
            except httpx.HTTPError:
                return False

        wait_for(answers, 30)
        assert subprocess.run([*command, "--check"], env=env, timeout=30).returncode == 0
        provider.synthesize(SynthesisRequest(text="very private words"))
        assert len(list(out.glob("*.wav"))) == 1
        began = time.monotonic()
        process.send_signal(signal.SIGTERM)
        log, _ = process.communicate(timeout=30)
        assert time.monotonic() - began < 15
    finally:
        process.kill()
    assert not list(out.iterdir())
    assert "worker stopped" in log
    assert TOKEN not in log and "very private words" not in log
