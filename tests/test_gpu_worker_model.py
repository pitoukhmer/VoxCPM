"""The worker's link to VoxCPM: first with a pretend model, then on a real NVIDIA GPU when there is one."""

import os
import sys
import types

import numpy as np
import pytest
import torch

from gpu_worker.engine import SetupError, VoxCPMEngine, fingerprint
from gpu_worker.schema import JobError, Work
from tests.gpu_worker_helpers import job, make_config, wait_for, wait_status


def make_work(**changes) -> Work:
    return Work(
        **{
            "text": "hello",
            "instruction": "",
            "seed": None,
            "reference": None,
            "reference_rate": 0,
            "reference_text": None,
            "cfg_value": 2.0,
            "steps": 10,
            "denoise": False,
            "max_audio_seconds": 0.0,
            **changes,
        }
    )


class FakeVoxCPM:
    """Same surface as voxcpm.VoxCPM, with a decoder module that is called once per step."""

    loads = []

    def __init__(self):
        self.tts_model = types.SimpleNamespace(
            feat_decoder=torch.nn.Identity(), sample_rate=48000, last_successful_seed=None
        )
        self.calls = []

    @classmethod
    def from_pretrained(cls, path, **kwargs):
        cls.loads.append((path, kwargs))
        return cls()

    def generate(self, **kwargs):
        self.calls.append(kwargs)
        for _ in range(5):
            self.tts_model.feat_decoder(torch.zeros(1))
        self.tts_model.last_successful_seed = 99
        return np.zeros(4800, dtype=np.float32)


@pytest.fixture
def model_dir(tmp_path):
    path = tmp_path / "model"
    path.mkdir()
    (path / "config.json").write_text('{"architecture": "voxcpm2"}')
    (path / "model.safetensors").write_bytes(b"weights")
    return path


@pytest.fixture
def engine(model_dir, monkeypatch):
    FakeVoxCPM.loads = []
    monkeypatch.setattr("voxcpm.VoxCPM", FakeVoxCPM)
    e = VoxCPMEngine(str(model_dir), "cpu")
    e.load()
    return e


def test_model_is_loaded_once_from_the_folder_only(engine, model_dir):
    engine.generate(make_work(), None, lambda: None)
    engine.generate(make_work(), None, lambda: None)
    assert len(FakeVoxCPM.loads) == 1
    path, kwargs = FakeVoxCPM.loads[0]
    assert path == str(model_dir) and kwargs["local_files_only"] is True and kwargs["load_denoiser"] is False
    assert engine.model_version == f"voxcpm2-{fingerprint(model_dir)}"


def test_model_version_changes_with_the_weights(model_dir):
    before = fingerprint(model_dir)
    (model_dir / "model.safetensors").write_bytes(b"other weights")
    assert fingerprint(model_dir) != before


@pytest.mark.parametrize("content", [None, '{"architecture": "voxcpm"}', "{"])
def test_wrong_model_folder_is_refused(tmp_path, content):
    if content:
        (tmp_path / "config.json").write_text(content)
    with pytest.raises(ValueError):
        VoxCPMEngine(str(tmp_path), "cpu").load()


@pytest.mark.skipif(torch.cuda.is_available(), reason="this computer has an NVIDIA GPU")
def test_cuda_never_falls_back_to_another_device(model_dir, monkeypatch):
    monkeypatch.setattr("voxcpm.VoxCPM", FakeVoxCPM)
    with pytest.raises(SetupError, match="'cuda' is not available"):
        VoxCPMEngine(str(model_dir), "cuda").load()


def test_prompt_is_the_same_as_in_the_app(engine, tmp_path):
    engine.generate(make_work(instruction="warm (female)", seed=3, steps=8), None, lambda: None)
    call = engine._model.calls[-1]
    assert call["text"] == "(warm female)hello"
    assert (call["normalize"], call["seed"], call["inference_timesteps"]) == (True, 3, 8)
    assert "reference_wav_path" not in call and "prompt_wav_path" not in call
    ref = tmp_path / "r.wav"
    engine.generate(make_work(), ref, lambda: None)
    assert engine._model.calls[-1]["reference_wav_path"] == str(ref)
    assert "prompt_wav_path" not in engine._model.calls[-1]
    engine.generate(make_work(reference_text="words"), ref, lambda: None)
    call = engine._model.calls[-1]
    assert (call["prompt_wav_path"], call["prompt_text"]) == (str(ref), "words")


def test_seed_that_was_used_is_returned(engine):
    audio, rate, seed = engine.generate(make_work(), None, lambda: None)
    assert (len(audio), rate, seed) == (4800, 48000, 99)


def test_a_line_is_made_in_one_pass_on_every_device(engine, tmp_path):
    line = "សួស្តី។ ខ្ញុំឈ្មោះដារ៉ា។ ថ្ងៃនេះយើងទៅផ្សារ។"
    for device in ("cpu", "cuda"):
        engine.device = device
        engine.generate(make_work(text=line, instruction="warm narrator"), None, lambda: None)
        assert engine._model.calls[-1]["chunk_long_text"] is False
        engine.generate(make_work(text=line), tmp_path / "reference.wav", lambda: None)
        assert engine._model.calls[-1]["chunk_long_text"] is False
    engine.generate(make_work(text="ក" * 400), tmp_path / "reference.wav", lambda: None)
    assert engine._model.calls[-1]["chunk_long_text"] is None


def test_recorded_voice_is_never_retried_with_another_seed(engine, tmp_path):
    engine.generate(make_work(seed=7), tmp_path / "reference.wav", lambda: None)
    call = engine._model.calls[-1]
    assert (call["retry_badcase"], call["seed"]) == (False, 7)
    # Without a recording a retry is the only guard against a runaway take.
    engine.generate(make_work(seed=7, instruction="deep voice"), None, lambda: None)
    assert engine._model.calls[-1]["retry_badcase"] is True


def test_style_on_a_recorded_voice_uses_the_recording_without_continuation(engine, tmp_path):
    ref = tmp_path / "reference.wav"
    engine.generate(make_work(instruction="speaking softly", reference_text="words"), ref, lambda: None)
    call = engine._model.calls[-1]
    assert call["text"] == "(speaking softly)hello"
    assert call["reference_wav_path"] == str(ref) and "prompt_wav_path" not in call


def test_model_can_be_stopped_between_steps(engine):
    steps = []

    def checkpoint():
        steps.append(1)
        if len(steps) == 3:
            raise JobError("timeout", "too long")

    with pytest.raises(JobError):
        engine.generate(make_work(), None, checkpoint)
    assert len(steps) == 3
    engine.generate(make_work(), None, lambda: None)  # nothing is left over from the stopped job
    assert len(steps) == 3


# ── Real NVIDIA GPU ──────────────────────────────────────────────────────────
# Run on the GPU server:  VOXCPM_MODEL=/path/to/VoxCPM2 pytest tests/test_gpu_worker_model.py -k on_cuda

needs_cuda = pytest.mark.skipif(not torch.cuda.is_available(), reason="no NVIDIA GPU (CUDA) on this computer")
MODEL = os.environ.get("VOXCPM_MODEL", "")
needs_model = pytest.mark.skipif(not os.path.isfile(os.path.join(MODEL, "config.json")), reason="VOXCPM_MODEL not set")


@needs_cuda
def test_gpu_can_calculate_on_cuda():
    x = torch.ones(64, 64, device="cuda")
    assert float((x @ x).sum()) == 64**3


@needs_cuda
@needs_model
def test_real_speech_and_cancelling_on_cuda(tmp_path):
    """The whole worker with the real model: load, make speech, stop a job, then make speech again."""
    from fastapi.testclient import TestClient

    from gpu_worker.app import create_app
    from tests.gpu_worker_helpers import AUTH

    app = create_app(make_config(tmp_path, mode="real", device="cuda", model=MODEL))
    with TestClient(app, headers=AUTH) as client:
        wait_for(lambda: app.state.runner.ready, 900)

        def finish(job_id):
            wait_for(lambda: client.get(f"/v1/jobs/{job_id}").json()["status"] not in ("queued", "running"), 180)
            return client.get(f"/v1/jobs/{job_id}").json()

        client.post("/v1/jobs", json=job("real-1", text="សួស្តី។ Hello."))
        body = finish("real-1")
        assert body["status"] == "completed", body["error"]
        assert body["audio"]["duration_seconds"] > 0.5
        client.post("/v1/jobs", json=job("real-2", text="This is a long sentence that will be stopped. " * 20))
        wait_status(client, "real-2", "running")
        client.delete("/v1/jobs/real-2")
        assert finish("real-2")["status"] == "cancelled"
        client.post("/v1/jobs", json=job("real-3", text="Hello again."))
        assert finish("real-3")["status"] == "completed"
    used = torch.cuda.max_memory_allocated() / 2**30
    print(f"peak GPU memory: {used:.1f} GB", file=sys.stderr)
    assert used < 24
