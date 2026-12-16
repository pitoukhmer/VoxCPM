"""End-to-end API tests using FastAPI TestClient in mock mode (no model load)."""

import io
import os
import tempfile
import wave

import numpy as np
import pytest

# Configure BEFORE importing the API so module-level config/output-dir pick these up.
_TMP_OUT = tempfile.mkdtemp(prefix="voxcpm_test_out_")
os.environ["TTS_MOCK_MODE"] = "true"
os.environ["VOXCPM_OUTPUT_DIR"] = _TMP_OUT
os.environ["VOXCPM_MAX_TEXT_LENGTH"] = "100"
os.environ["VOXCPM_REQUIRE_AUTH"] = "false"  # default open for most tests

from fastapi.testclient import TestClient  # noqa: E402

from voxcpm.service import config as config_mod  # noqa: E402
from voxcpm.service import reset_provider  # noqa: E402
import api as api_mod  # noqa: E402


@pytest.fixture()
def client():
    config_mod.reset_config()
    reset_provider()  # fresh mock provider from env
    with TestClient(api_mod.api) as c:
        yield c


def _wav_bytes(seconds=0.5, sr=16000):
    n = int(seconds * sr)
    data = (0.1 * np.sin(np.linspace(0, 50, n)) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(data.tobytes())
    return buf.getvalue()


# ---- health / readiness ----


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_ready_reports_mock_provider(client):
    r = client.get("/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["ready"] is True
    assert body["provider"] == "mock"
    assert "version" in body


# ---- generation ----


def test_generate_returns_file_and_request_id(client):
    r = client.post("/api/generate", json={"text": "hello world"})
    assert r.status_code == 200
    body = r.json()
    assert body["file"].endswith(".wav")
    assert "request_id" in body
    assert os.path.join(_TMP_OUT, body["file"])
    assert os.path.exists(os.path.join(_TMP_OUT, body["file"]))


def test_tts_direct_streams_audio(client):
    r = client.post("/api/tts", json={"text": "stream me"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/wav"
    assert "X-Request-ID" in r.headers
    assert len(r.content) > 100


def test_empty_text_rejected_with_envelope(client):
    r = client.post("/api/generate", json={"text": "   "})
    assert r.status_code == 400
    err = r.json()["error"]
    assert err["code"] == "empty_text"
    assert "request_id" in err


def test_text_too_long_rejected(client):
    r = client.post("/api/generate", json={"text": "x" * 500})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "text_too_long"


def test_invalid_profile_id_rejected(client):
    r = client.post("/api/generate", json={"text": "hi", "reference_profile_id": "does-not-exist"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "invalid_speaker"


@pytest.mark.parametrize("field", ["voice", "voice_id"])
@pytest.mark.parametrize("path", ["/api/generate", "/api/tts"])
def test_unknown_voice_name_rejected(client, field, path):
    """An unknown voice name must not silently fall back to the default voice."""
    r = client.post(path, json={"text": "hi", field: "NoSuchVoice-zz9"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "invalid_speaker"


def test_unknown_voice_rejected_on_elevenlabs_route(client):
    r = client.post("/v1/text-to-speech/NoSuchVoice-zz9", json={"text": "hi"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "invalid_speaker"


def test_blank_voice_uses_default(client):
    """An empty or whitespace voice means "no voice requested", not an unknown one."""
    r = client.post("/api/generate", json={"text": "hi", "voice": "   "})
    assert r.status_code == 200


def test_script_unknown_profile_rejected(client):
    r = client.post(
        "/api/generate-script",
        json={"script": "A: Hello there.", "character_profiles": {"A": "does-not-exist"}},
    )
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "invalid_speaker"


# ---- download / path traversal ----


def test_download_roundtrip(client):
    gen = client.post("/api/generate", json={"text": "download me"}).json()
    r = client.get(f"/api/download/{gen['file']}")
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/wav"


def test_download_traversal_blocked(client):
    r = client.get("/api/download/..%2f..%2fetc%2fpasswd")
    assert r.status_code in (400, 404)
    # It must NOT return a real system file.
    assert b"root:" not in r.content


def test_download_missing_file(client):
    r = client.get("/api/download/nope-not-here.wav")
    assert r.status_code == 404


# ---- profiles + consent ----


def test_create_profile_without_audio(client):
    r = client.post("/api/profiles", data={"name": "TestVoice"})
    assert r.status_code == 200
    pid = r.json()["id"]
    # cleanup
    client.delete(f"/api/profiles/{pid}")


def test_profile_reference_requires_consent(client):
    files = {"reference_audio": ("ref.wav", _wav_bytes(), "audio/wav")}
    r = client.post("/api/profiles", data={"name": "NoConsent", "consent": "false"}, files=files)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "voice_consent_required"


def test_profile_reference_bad_extension_rejected(client):
    files = {"reference_audio": ("ref.txt", b"xxxx", "text/plain")}
    r = client.post("/api/profiles", data={"name": "BadExt", "consent": "true"}, files=files)
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "unsupported_audio_format"


def test_profile_reference_with_consent_ok(client):
    files = {"reference_audio": ("ref.wav", _wav_bytes(), "audio/wav")}
    r = client.post("/api/profiles", data={"name": "WithConsent", "consent": "true"}, files=files)
    assert r.status_code == 200
    client.delete(f"/api/profiles/{r.json()['id']}")


def test_profile_reference_oversized_upload_rejected(client, monkeypatch):
    monkeypatch.setenv("VOXCPM_MAX_UPLOAD_MB", "0.001")  # ~1 KB
    config_mod.reset_config()
    files = {"reference_audio": ("big.wav", _wav_bytes(seconds=1.0), "audio/wav")}
    r = client.post("/api/profiles", data={"name": "TooBig", "consent": "true"}, files=files)
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "upload_too_large"


def test_profile_reference_undecodable_audio_hides_paths(client):
    files = {"reference_audio": ("ref.wav", b"not really audio" * 64, "audio/wav")}
    r = client.post("/api/profiles", data={"name": "Garbage", "consent": "true"}, files=files)
    assert r.status_code == 400
    body = r.json()["error"]
    assert body["code"] == "invalid_audio"
    assert "/" not in body["message"] and "tmp_" not in body["message"]


def test_internal_error_does_not_leak_exception_text(client, monkeypatch):
    def boom(syn, ticket):
        raise RuntimeError("/Users/secret/path/model.safetensors missing")

    monkeypatch.setattr(api_mod, "_make", boom)
    for route in ("/api/generate", "/api/tts"):
        r = client.post(route, json={"text": "hello"})
        assert r.status_code == 500
        detail = r.json()["detail"]
        assert detail["code"] == "internal_error"
        assert detail["request_id"]
        assert "/Users" not in r.text and "safetensors" not in r.text


# ---- auth gating ----


def test_auth_required_when_configured(client, monkeypatch):
    monkeypatch.setenv("VOXCPM_REQUIRE_AUTH", "true")
    config_mod.reset_config()
    r = client.post("/api/generate", json={"text": "hi"})
    assert r.status_code == 401


def test_production_auth_flow_with_valid_and_invalid_keys(client, monkeypatch, tmp_path):
    """Verify production auth posture: 401 without/invalid key, 200 with valid key, no secret leak."""
    from voxcpm.api_keys import APIKeyStore

    tmp_store = APIKeyStore(file_path=tmp_path / "test_keys.json")
    created = tmp_store.create(name="Local Audit Key")

    monkeypatch.setattr(api_mod, "get_api_key_store", lambda: tmp_store)
    monkeypatch.setenv("VOXCPM_REQUIRE_AUTH", "true")
    monkeypatch.setenv("VOXCPM_ENABLE_SHARE", "false")
    config_mod.reset_config()

    # 1. Unauthenticated requests to TTS endpoints return 401.
    assert client.post("/api/generate", json={"text": "hi"}).status_code == 401
    assert client.post("/api/tts", json={"text": "hi"}).status_code == 401
    assert client.post("/v1/text-to-speech/default", json={"text": "hi"}).status_code == 401

    # 2. Invalid key returns 401.
    r_bad = client.post(
        "/api/generate",
        json={"text": "hi"},
        headers={"X-API-Key": "vox_live_invalid_test_key_0000"},
    )
    assert r_bad.status_code == 401

    # 3. Valid key via X-API-Key succeeds and does not leak key in response.
    r_ok = client.post(
        "/api/generate",
        json={"text": "hello authenticated"},
        headers={"X-API-Key": created.key},
    )
    assert r_ok.status_code == 200
    assert created.key not in r_ok.text

    # 4. Valid key via Authorization: Bearer succeeds.
    r_bearer = client.post(
        "/api/tts",
        json={"text": "hello bearer"},
        headers={"Authorization": f"Bearer {created.key}"},
    )
    assert r_bearer.status_code == 200
    assert r_bearer.headers["content-type"] == "audio/wav"

    # 5. Public share is disabled in config.
    assert config_mod.get_config().enable_share is False

    # 6. Revoked/disabled key is rejected with 401.
    tmp_store.toggle_active(created.id)
    r_revoked = client.post(
        "/api/generate",
        json={"text": "after revoke"},
        headers={"X-API-Key": created.key},
    )
    assert r_revoked.status_code == 401


def test_profile_reference_audio_requires_auth(client, monkeypatch, tmp_path):
    from voxcpm.api_keys import APIKeyStore

    files = {"reference_audio": ("ref.wav", _wav_bytes(), "audio/wav")}
    created = client.post("/api/profiles", data={"name": "AuthAudio", "consent": "true"}, files=files)
    assert created.status_code == 200
    pid = created.json()["id"]
    try:
        monkeypatch.setenv("VOXCPM_REQUIRE_AUTH", "true")
        config_mod.reset_config()
        tmp_store = APIKeyStore(file_path=tmp_path / "keys.json")
        secret = tmp_store.create(name="audio-test").key
        monkeypatch.setattr(api_mod, "get_api_key_store", lambda: tmp_store)

        assert client.get(f"/api/profiles/{pid}/audio").status_code == 401
        assert client.get(f"/api/profiles/{pid}/audio", headers={"X-API-Key": "vox_live_wrong"}).status_code == 401
        ok = client.get(f"/api/profiles/{pid}/audio", headers={"X-API-Key": secret})
        assert ok.status_code == 200
        assert ok.headers["content-type"].startswith("audio/")
    finally:
        monkeypatch.setenv("VOXCPM_REQUIRE_AUTH", "false")
        config_mod.reset_config()
        client.delete(f"/api/profiles/{pid}")


def test_themes_open_without_auth(client, monkeypatch):
    monkeypatch.setenv("VOXCPM_REQUIRE_AUTH", "true")
    config_mod.reset_config()
    r = client.get("/api/themes")
    assert r.status_code == 200


# ---- valid profile resolution (end-to-end) ----


def test_generate_with_valid_profile_id_resolves(client):
    """A profile that exists resolves and generation succeeds (no invalid_speaker)."""
    pid = client.post("/api/profiles", data={"name": "ResolveMe"}).json()["id"]
    try:
        r = client.post("/api/generate", json={"text": "hi", "reference_profile_id": pid})
        assert r.status_code == 200
        assert r.json()["file"].endswith(".wav")
    finally:
        client.delete(f"/api/profiles/{pid}")


def test_generate_with_valid_voice_name_resolves(client):
    """A profile resolvable by name works via the `voice` field."""
    created = client.post("/api/profiles", data={"name": "NamedVoiceX"}).json()
    pid = created["id"]
    try:
        r = client.post("/api/generate", json={"text": "hi", "voice": "NamedVoiceX"})
        assert r.status_code == 200
    finally:
        client.delete(f"/api/profiles/{pid}")


# ---- readiness failure returned safely (provider init error) ----


def test_ready_returns_503_safely_when_provider_not_ready():
    """If the provider is not loaded, /ready reports 503 with a safe body (no secrets)."""
    from voxcpm.service import set_provider
    from voxcpm.service.providers import MockTTSProvider

    config_mod.reset_config()
    set_provider(MockTTSProvider())  # constructed but NOT loaded -> is_ready False
    try:
        with TestClient(api_mod.api) as c:
            r = c.get("/ready")
        assert r.status_code == 503
        body = r.json()
        assert body["ready"] is False
        # No secret-like fields leak in the readiness body.
        blob = str(body).lower()
        for forbidden in ("key", "secret", "token", "password"):
            assert forbidden not in blob
    finally:
        set_provider(None)


# ── Ready-made voices for other apps ───────────────────────────────────────

def test_every_listed_ready_made_voice_can_be_used(client, monkeypatch):
    """Other apps list the voices, then speak with the id they were given."""
    from voxcpm.voice_catalog import PRESET_VOICES

    made = []
    provider = api_mod.get_provider()
    original = provider.synthesize
    monkeypatch.setattr(provider, "synthesize", lambda req: made.append(req) or original(req))

    listed = {v["voice_id"] for v in client.get("/v1/voices").json()["voices"]}
    for preset in PRESET_VOICES:
        assert preset["id"] in listed
        r = client.post(f"/v1/text-to-speech/{preset['id']}", json={"text": "សួស្តី"})
        assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
        # The same voice as in the studio, every time.
        assert (made[-1].control_instruction, made[-1].seed) == (preset["instruction"], preset["seed"])


def test_ready_made_voice_keeps_the_callers_tone_and_seed(client, monkeypatch):
    made = []
    provider = api_mod.get_provider()
    original = provider.synthesize
    monkeypatch.setattr(provider, "synthesize", lambda req: made.append(req) or original(req))
    r = client.post("/api/generate", json={"text": "hi", "voice": "deep-man", "control_instruction": "slowly", "seed": 7})
    assert r.status_code == 200
    assert made[-1].control_instruction.endswith("male voice, slowly") and made[-1].seed == 7
