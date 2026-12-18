"""One voice must sound like the same person on every line.

Covers the generation policy, anchors for ready-made voices, transcripts for recorded
voices, locking a described voice with a kept take, and keeping style apart from the
voice. Uses synthetic owners, mock speech and generated tones only.
"""

import pytest

import api
import studio_api
from tests.gpu_worker_helpers import recording
from tests.test_studio_api import env, _finish, _signed_in  # noqa: F401
from voxcpm.service.config import get_config, reset_config
from voxcpm import anchors, transcribe
from voxcpm.anchors import ANCHOR_TEXT, AnchorStore
from voxcpm.storage import VoiceProfile, get_profile_store
from voxcpm.voice_catalog import get_preset
from voxcpm.voice_policy import generation_kwargs

KHMER_LINE = "សួស្តី។ ខ្ញុំឈ្មោះដារ៉ា។"


@pytest.fixture
def isolated(env, monkeypatch, tmp_path):  # noqa: F811
    output = tmp_path / "audio"
    output.mkdir()
    monkeypatch.setenv("VOXCPM_OUTPUT_DIR", str(output))
    monkeypatch.setenv("TTS_BACKEND", "mock")
    monkeypatch.setenv("TTS_MOCK_MODE", "true")
    reset_config()
    monkeypatch.setattr(api, "OUTPUT_DIR", output)
    monkeypatch.setattr(api, "_CONFIG", get_config())
    return env


# ── Generation policy ─────────────────────────────────────────────────────


def test_recording_with_transcript_continues_as_the_speaker():
    kwargs, mode = generation_kwargs("A new line.", reference_path="/r.wav", reference_text="What was said.")
    assert mode == "continuation"
    assert kwargs["text"] == "A new line."
    assert (kwargs["prompt_wav_path"], kwargs["prompt_text"], kwargs["reference_wav_path"]) == (
        "/r.wav",
        "What was said.",
        "/r.wav",
    )
    assert kwargs["chunk_long_text"] is False and kwargs["retry_badcase"] is False


def test_style_keeps_the_recording_and_only_directs_the_delivery():
    kwargs, mode = generation_kwargs(
        "Line.", instruction="speaking (softly)", reference_path="/r.wav", reference_text="What was said."
    )
    assert mode == "reference"
    assert kwargs["text"] == "(speaking softly)Line."
    assert kwargs["reference_wav_path"] == "/r.wav" and "prompt_wav_path" not in kwargs
    assert kwargs["retry_badcase"] is False


def test_transcript_in_another_script_uses_the_recording_alone():
    kwargs, mode = generation_kwargs("An English line.", reference_path="/r.wav", reference_text=ANCHOR_TEXT["km"])
    assert mode == "reference" and "prompt_text" not in kwargs
    kwargs, mode = generation_kwargs(KHMER_LINE, reference_path="/r.wav", reference_text=ANCHOR_TEXT["km"])
    assert mode == "continuation"


def test_described_voice_keeps_its_retry_but_is_made_in_one_pass():
    kwargs, mode = generation_kwargs(KHMER_LINE, instruction="deep male voice")
    assert mode == "description"
    assert kwargs["text"] == f"(deep male voice){KHMER_LINE}"
    assert kwargs["chunk_long_text"] is False and kwargs["retry_badcase"] is True
    assert "reference_wav_path" not in kwargs


def test_long_passages_are_still_split(monkeypatch):
    kwargs, _ = generation_kwargs("ក" * 301, reference_path="/r.wav")
    assert kwargs["chunk_long_text"] is None
    monkeypatch.setenv("VOXCPM_SINGLE_PASS_MAX_CHARS", "500")
    kwargs, _ = generation_kwargs("ក" * 301, reference_path="/r.wav")
    assert kwargs["chunk_long_text"] is False


# ── Anchors for ready-made voices ─────────────────────────────────────────


def _wav_file(path, seconds=8.0):
    path.write_bytes(recording(seconds=seconds, rate=48000))
    return path


def test_anchor_store_keeps_a_listened_take(tmp_path):
    store = AnchorStore(tmp_path / "anchors")
    assert store.get("deep-man") is None
    take = store.add_take("deep-man", 41, _wav_file(tmp_path / "t.wav"), ANCHOR_TEXT["km"], "voxcpm2-abc")
    assert [t.seed for t in store.takes("deep-man")] == [41]
    anchor = store.keep("deep-man", take.seed)
    again = store.get("deep-man")
    assert (again.path, again.text, again.seed, again.model_version) == (
        anchor.path,
        ANCHOR_TEXT["km"],
        41,
        "voxcpm2-abc",
    )
    with pytest.raises(FileNotFoundError):
        store.keep("deep-man", 42)
    for bad in ("../x", "_takes", ""):
        assert store.get(bad) is None
        with pytest.raises(ValueError):
            store.add_take(bad, 1, tmp_path / "t.wav", "x")
    assert store.remove("deep-man") and store.get("deep-man") is None


@pytest.fixture
def anchor_store(tmp_path, monkeypatch):
    store = AnchorStore(tmp_path / "anchors")
    monkeypatch.setattr(anchors, "_store", store)
    return store


def test_anchored_preset_sends_its_take_and_only_the_style(isolated, anchor_store, tmp_path):  # noqa: F811
    anchor_store.add_take("deep-man", 77, _wav_file(tmp_path / "t.wav"), ANCHOR_TEXT["km"])
    anchor_store.keep("deep-man", 77)
    syn = api._prepare(api.GenerateRequest(text=KHMER_LINE, voice="deep-man", control_instruction="calmly"))
    assert syn.reference_wav_path == anchor_store.get("deep-man").path
    assert syn.prompt_text == ANCHOR_TEXT["km"] and syn.synthetic_reference
    assert syn.control_instruction == "calmly" and syn.seed == 77
    # Another ready-made voice without an anchor is still its description.
    other = api._prepare(api.GenerateRequest(text=KHMER_LINE, voice="warm-woman"))
    preset = get_preset("warm-woman")
    assert other.reference_wav_path is None and other.control_instruction == preset["instruction"]


def test_broken_preset_anchor_falls_back_to_the_description(isolated, anchor_store, tmp_path):  # noqa: F811
    anchor_store.add_take("deep-man", 5, _wav_file(tmp_path / "t.wav"), ANCHOR_TEXT["km"])
    path = anchor_store.keep("deep-man", 5).path
    open(path, "wb").write(b"not audio")
    syn = api._prepare(api.GenerateRequest(text=KHMER_LINE, voice="deep-man"))
    assert syn.reference_wav_path is None and syn.control_instruction == get_preset("deep-man")["instruction"]


def test_catalog_says_which_ready_made_voices_are_locked(isolated, anchor_store, tmp_path):  # noqa: F811
    app, keys, _ = isolated
    anchor_store.add_take("elder-man", 3, _wav_file(tmp_path / "t.wav"), ANCHOR_TEXT["km"])
    anchor_store.keep("elder-man", 3)
    voices = _signed_in(app, keys.create("Viewer")).get("/api/catalog").json()["voices"]
    locked = {v["id"]: v["locked"] for v in voices}
    assert locked["elder-man"] is True and locked["deep-man"] is False
    assert all("instruction" not in v and "seed" not in v for v in voices)


def test_kept_take_is_marked_as_made_by_the_model(isolated, anchor_store, tmp_path, monkeypatch):  # noqa: F811
    anchor_store.add_take("deep-man", 9, _wav_file(tmp_path / "t.wav"), ANCHOR_TEXT["km"])
    anchor_store.keep("deep-man", 9)
    seen = []
    real = api._make
    monkeypatch.setattr(api, "_make", lambda syn, ticket: (seen.append(syn), real(syn, ticket))[1])
    app, keys, _ = isolated
    user = _signed_in(app, keys.create("Listener"))
    assert user.post("/api/tts", json={"text": KHMER_LINE, "voice": "deep-man"}).status_code == 200
    assert seen and all(s.synthetic_reference and s.reference_wav_path for s in seen)


# ── Recorded voices and their transcripts ─────────────────────────────────


def _upload(client, **data):
    return client.post(
        "/api/profiles",
        data={"name": "Narrator", "consent": "true", **data},
        files={"reference_audio": ("voice.wav", recording(seconds=6), "audio/wav")},
    )


def test_typed_transcript_is_sent_with_the_recording(isolated, monkeypatch):  # noqa: F811
    app, keys, _ = isolated
    owner = keys.create("Owner")
    user = _signed_in(app, owner)
    made = _upload(user, reference_text="  Hello,   this is my voice. ")
    assert made.status_code == 200
    profile = get_profile_store().load(made.json()["id"])
    assert (profile.reference_text, profile.reference_text_source) == ("Hello, this is my voice.", "typed")
    profile.control_instruction = "An old description"
    get_profile_store().save(profile)
    syn = api._prepare(api.GenerateRequest(text="A line.", voice=profile.id, control_instruction="slowly"), owner)
    assert syn.prompt_text == "Hello, this is my voice." and not syn.synthetic_reference
    # Style is the line's own; the voice's description never changes who speaks.
    assert syn.control_instruction == "slowly"


def test_blank_transcript_is_filled_in_when_recognition_is_on(isolated, monkeypatch):  # noqa: F811
    app, keys, _ = isolated
    user = _signed_in(app, keys.create("Owner"))
    monkeypatch.setattr(api, "transcribe", lambda path: "Heard words")
    made = _upload(user).json()
    assert (made["reference_text"], made["reference_text_source"]) == ("Heard words", "auto")
    monkeypatch.setattr(api, "transcribe", lambda path: "")
    made = _upload(user).json()
    assert (made["reference_text"], made["reference_text_source"]) == ("", "")


def test_recognition_is_off_by_default(monkeypatch):
    monkeypatch.delenv("VOXCPM_ASR", raising=False)
    assert not transcribe.transcription_available()
    assert transcribe.transcribe("/no/such/file.wav") == ""


def test_transcript_is_private_to_the_voice_owner(isolated):  # noqa: F811
    app, keys, _ = isolated
    owner = _signed_in(app, keys.create("Owner"))
    other = _signed_in(app, keys.create("Other"))
    made = _upload(owner, reference_text="Secret words").json()
    store = get_profile_store()
    profile = store.load(made["id"])
    profile.shared = True
    store.save(profile)
    mine = next(p for p in owner.get("/api/profiles").json()["profiles"] if p["id"] == made["id"])
    theirs = next(p for p in other.get("/api/profiles").json()["profiles"] if p["id"] == made["id"])
    assert mine["reference_text"] == "Secret words" and "reference_text" not in theirs
    view = next(v for v in other.get("/api/studio/voices").json()["voices"] if v["id"] == made["id"])
    assert "transcript" not in view


def test_owner_can_correct_the_transcript(isolated):  # noqa: F811
    app, keys, _ = isolated
    owner = _signed_in(app, keys.create("Owner"))
    made = _upload(owner).json()
    view = owner.patch(f"/api/studio/voices/{made['id']}", json={"transcript": "Corrected words"}).json()
    assert (view["transcript"], view["transcript_source"], view["locked"]) == ("Corrected words", "typed", True)


# ── Locking a voice made from a description ──────────────────────────────


@pytest.fixture
def described(isolated, monkeypatch):  # noqa: F811
    app, keys, _ = isolated
    owner = keys.create("Owner")
    user = _signed_in(app, owner)
    made = user.post("/api/profiles", data={"name": "Grandma", "control_instruction": "A kind old woman"}).json()
    return user, owner, made["id"]


def test_takes_need_the_real_model(described):
    user, _, voice = described
    answer = user.post(f"/api/studio/voices/{voice}/take", json={})
    assert answer.status_code == 409 and answer.json()["error"]["code"] == "test_mode"


def test_keeping_a_take_locks_the_voice(described, monkeypatch):
    user, owner, voice = described
    monkeypatch.setattr(studio_api, "_require_real_voice_model", lambda: None)
    made = []
    provider = api.get_provider()
    synth = provider.synthesize
    monkeypatch.setattr(provider, "synthesize", lambda req: made.append(req) or synth(req))

    job = _finish(user, user.post(f"/api/studio/voices/{voice}/take", json={"language": "km", "seed": 1234}))
    assert job["status"] == "completed" and job["result"]["seed"] == 1234
    take_request = made[-1]
    assert take_request.text == ANCHOR_TEXT["km"] and take_request.control_instruction == "A kind old woman"
    assert take_request.reference_wav_path is None
    view = next(v for v in user.get("/api/studio/voices").json()["voices"] if v["id"] == voice)
    assert view["locked"] is False and view["take"] == {"seed": 1234}
    assert user.get(f"/api/studio/voices/{voice}/take/audio").content.startswith(b"RIFF")

    view = user.post(f"/api/studio/voices/{voice}/take/keep").json()
    assert view["locked"] is True and view["take"] is None
    profile = get_profile_store().load(voice)
    assert (profile.anchor_text, profile.anchor_seed, profile.voice_seed) == (ANCHOR_TEXT["km"], 1234, 1234)
    assert user.get(f"/api/studio/voices/{voice}/anchor/audio").content.startswith(b"RIFF")

    # Every line now starts from the kept take, with the line's style apart from the voice.
    syn = api._prepare(api.GenerateRequest(text=KHMER_LINE, voice=voice, control_instruction="whispering"), owner)
    assert syn.reference_wav_path == get_profile_store().anchor_path(voice)
    assert (syn.prompt_text, syn.synthetic_reference, syn.seed) == (ANCHOR_TEXT["km"], True, 1234)
    assert syn.control_instruction == "whispering"

    # A new description no longer matches the take, so the voice is unlocked.
    view = user.patch(f"/api/studio/voices/{voice}", json={"instruction": "A young boy"}).json()
    assert view["locked"] is False and get_profile_store().anchor_path(voice) is None


def test_script_lines_share_the_same_anchor_and_seed(described, monkeypatch):
    user, owner, voice = described
    monkeypatch.setattr(studio_api, "_require_real_voice_model", lambda: None)
    _finish(user, user.post(f"/api/studio/voices/{voice}/take", json={"seed": 55}))
    user.post(f"/api/studio/voices/{voice}/take/keep")
    made = []
    provider = api.get_provider()
    synth = provider.synthesize
    monkeypatch.setattr(provider, "synthesize", lambda req: made.append(req) or synth(req))
    script = "[Grandma] សួស្តីចៅ។\n[Dara] ជម្រាបសួរលោកយាយ។\n[Grandma] ចូលមកញ៉ាំបាយ។"
    job = _finish(
        user, user.post("/api/studio/script", json={"script": script, "cast": {"Grandma": voice, "Dara": "gentle-man"}})
    )
    assert job["status"] == "completed"
    grandma = [r for r in made if r.reference_wav_path]
    assert len(grandma) == 2
    assert {(r.reference_wav_path, r.seed, r.prompt_text) for r in grandma} == {
        (get_profile_store().anchor_path(voice), 55, ANCHOR_TEXT["km"])
    }


def test_keep_needs_a_take_and_recorded_voices_need_none(described, isolated):  # noqa: F811
    user, _, voice = described
    answer = user.post(f"/api/studio/voices/{voice}/take/keep")
    assert answer.status_code == 404 and answer.json()["error"]["code"] == "no_take"
    recorded = _upload(user).json()
    answer = user.post(f"/api/studio/voices/{recorded['id']}/take", json={})
    assert answer.status_code == 409 and answer.json()["error"]["code"] == "voice_has_recording"


def test_others_cannot_make_or_hear_takes(described, isolated):  # noqa: F811
    app, keys, _ = isolated
    _, _, voice = described
    other = _signed_in(app, keys.create("Other"))
    assert other.post(f"/api/studio/voices/{voice}/take", json={}).status_code == 404
    assert other.get(f"/api/studio/voices/{voice}/take/audio").status_code == 404
    assert other.get(f"/api/studio/voices/{voice}/anchor/audio").status_code == 404


def test_missing_kept_take_is_an_error_not_a_new_voice(described, monkeypatch):
    user, owner, voice = described
    store = get_profile_store()
    profile = store.load(voice)
    profile.has_anchor, profile.anchor_text = True, ANCHOR_TEXT["km"]
    store.save(profile)
    with pytest.raises(api.ValidationError) as err:
        api._prepare(api.GenerateRequest(text=KHMER_LINE, voice=voice), owner)
    assert err.value.code == "invalid_reference_audio"


def test_profiles_saved_before_this_change_still_load():
    old = {"id": "11111111-2222-3333-4444-555555555555", "name": "Old", "has_reference_audio": True}
    profile = VoiceProfile.from_dict(old)
    assert profile.reference_text == "" and not profile.has_anchor and profile.anchored


# ── Operator script for the ready-made voices ────────────────────────────


def test_operator_makes_lists_keeps_and_removes_takes(anchor_store, capsys):
    import importlib.util
    from pathlib import Path

    from voxcpm.service.providers import MockTTSProvider

    spec = importlib.util.spec_from_file_location(
        "anchor_voices", Path(__file__).resolve().parents[1] / "scripts" / "anchor_voices.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    made = script.make_takes(["deep-man"], 2, "km", provider=MockTTSProvider())
    assert len(made) == 2 and made[0].seed == get_preset("deep-man")["seed"]
    assert anchor_store.get("deep-man") is None  # nothing changes until a take is kept
    assert script.main(["keep", "deep-man", str(made[1].seed)]) == 0
    assert anchor_store.get("deep-man").seed == made[1].seed
    assert script.main(["keep", "deep-man", "1"]) == 1
    script.main(["list"])
    assert f"kept seed {made[1].seed}" in capsys.readouterr().out
    assert script.main(["remove", "deep-man"]) == 0 and anchor_store.get("deep-man") is None


def test_operator_script_refuses_test_tones(monkeypatch):
    import importlib.util
    from pathlib import Path

    monkeypatch.setenv("TTS_MOCK_MODE", "true")
    from voxcpm.service import reset_config

    reset_config()
    spec = importlib.util.spec_from_file_location(
        "anchor_voices", Path(__file__).resolve().parents[1] / "scripts" / "anchor_voices.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    with pytest.raises(SystemExit, match="Test mode"):
        script.main(["takes", "--voice", "deep-man", "--count", "1"])
    reset_config()
