"""Studio endpoints: sign-in, per-customer separation, jobs, and id safety (mock mode)."""

import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import tests.test_api_endpoints  # noqa: F401  (sets mock-mode env before api is imported)
import api as api_mod
import studio_api
from voxcpm.voice_catalog import PRESET_VOICES
from voxcpm import activity, project_store, storage
from voxcpm.api_keys import APIKeyStore
from voxcpm.service import config as config_mod
from voxcpm.service import reset_provider


@pytest.fixture()
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("VOXCPM_REQUIRE_AUTH", "true")
    monkeypatch.setenv("VOXCPM_MAX_TEXT_LENGTH", "500")
    config_mod.reset_config()
    reset_provider()
    keys = APIKeyStore(tmp_path / "keys.json")
    monkeypatch.setattr(api_mod, "get_api_key_store", lambda: keys)
    monkeypatch.setattr(storage, "_store", storage.ProfileStore(tmp_path / "profiles"))
    monkeypatch.setattr(project_store, "_pstore", project_store.ProjectStore(tmp_path / "projects"))
    monkeypatch.setattr(activity, "_store", activity.ActivityStore(tmp_path / "activity"))
    monkeypatch.setattr(studio_api, "load_site", lambda: {"demo_enabled": True})
    studio_api._demo_calls.clear()
    app = FastAPI()
    app.include_router(api_mod.api.router)
    app.include_router(studio_api.router)
    app.add_exception_handler(api_mod.ValidationError, api_mod._validation_handler)
    yield app, keys, tmp_path
    config_mod.reset_config()


def _signed_in(app, key):
    c = TestClient(app)
    assert c.post("/api/session", json={"key": key.key}).status_code == 200
    return c


def _finish(c, r, base="/api/studio/jobs/"):
    assert r.status_code == 200, r.text
    for _ in range(200):
        job = c.get(base + r.json()["id"]).json()
        if job["status"] not in ("queued", "running"):
            return job
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_studio_needs_a_session(env):
    app, _, _ = env
    c = TestClient(app)
    for path in ("voices", "history", "projects", "usage"):
        assert c.get(f"/api/studio/{path}").status_code == 401
    assert c.post("/api/session", json={"key": "vox_live_nope"}).status_code == 401


def test_session_cookie_hides_key_and_ends_when_key_is_disabled(env):
    app, keys, _ = env
    key = keys.create("A")
    c = _signed_in(app, key)
    assert key.key not in c.cookies["koda_session"]
    assert c.get("/api/session").json()["name"] == "A"
    assert keys.get_by_id(key.id).last_used_at
    keys.toggle_active(key.id)
    assert c.get("/api/session").status_code == 401


def test_forged_session_is_rejected(env):
    app, keys, _ = env
    key = keys.create("A")
    c = TestClient(app)
    c.cookies.set("koda_session", f"{key.id}.{int(time.time()) + 999}.{'0' * 64}")
    assert c.get("/api/session").status_code == 401


def test_speech_job_history_and_downloads(env):
    app, keys, _ = env
    c = _signed_in(app, keys.create("A"))
    job = _finish(c, c.post("/api/studio/speech", json={"text": "សួស្តី hello", "voice": "warm-woman"}))
    assert job["status"] == "completed", job
    item = c.get("/api/studio/history").json()["items"][0]
    assert item["available"] and item["characters"] == len("សួស្តី hello")
    assert c.get(f"/api/studio/audio/{item['id']}").headers["content-type"] == "audio/wav"
    mp3 = c.get(f"/api/studio/audio/{item['id']}?format=mp3&download=true")
    assert mp3.headers["content-type"] == "audio/mpeg" and len(mp3.content) > 100
    assert c.get("/api/studio/usage").json()["month"]["generations"] == 1


def test_script_job_has_subtitles(env):
    app, keys, _ = env
    c = _signed_in(app, keys.create("A"))
    body = {"script": "[Dara] Hello.\n[Sophea] Hi there.", "cast": {"Dara": "deep-man"}}
    r = c.post("/api/studio/script", json=body)
    assert r.status_code == 400 and "Sophea" in r.json()["error"]["message"]
    body["cast"]["Sophea"] = "warm-woman"
    job = _finish(c, c.post("/api/studio/script", json=body))
    assert job["status"] == "completed", job
    srt = c.get(f"/api/studio/audio/{job['result']['id']}?format=srt").text
    assert "[Sophea] Hi there." in srt and "-->" in srt


def test_customers_cannot_see_each_other(env):
    app, keys, _ = env
    a, b = _signed_in(app, keys.create("A")), _signed_in(app, keys.create("B"))
    boss = _signed_in(app, keys.create("Boss", role="admin"))
    vid = a.post("/api/profiles", data={"name": "Private voice"}).json()["id"]
    pid = a.post("/api/studio/projects", json={"name": "Secret film"}).json()["id"]
    job = _finish(a, a.post("/api/studio/speech", json={"text": "mine", "voice": vid}))

    assert b.get("/api/studio/voices").json()["voices"] == []
    assert b.get("/api/profiles").json()["profiles"] == []
    # Only the ready-made voices everyone has, nothing of A's.
    assert [v["voice_id"] for v in b.get("/v1/voices").json()["voices"]] == [p["id"] for p in PRESET_VOICES]
    assert b.post(f"/v1/text-to-speech/{vid}", json={"text": "x"}).status_code == 404
    assert b.get("/api/studio/projects").json()["projects"] == []
    assert b.post("/api/studio/speech", json={"text": "x", "voice": vid}).status_code == 404
    assert b.post("/api/generate", json={"text": "x", "voice": "Private"}).status_code == 404
    assert b.delete(f"/api/profiles/{vid}").status_code == 404
    assert b.delete(f"/api/studio/projects/{pid}").status_code == 404
    assert b.get(f"/api/studio/audio/{job['result']['id']}").status_code == 404
    assert b.get(f"/api/studio/jobs/{job['id']}").status_code == 404
    assert [v["id"] for v in boss.get("/api/studio/voices").json()["voices"]] == [vid]


def test_customer_key_cannot_manage_keys(env):
    app, keys, _ = env
    other = keys.create("B")
    a = _signed_in(app, keys.create("A"))
    assert a.get("/api/keys").status_code == 403
    assert a.get(f"/api/keys/{other.id}/reveal").status_code == 403
    assert a.post("/api/keys", json={"name": "x"}).status_code == 403
    assert _signed_in(app, keys.create("Boss", role="admin")).get("/api/keys").status_code == 200


def test_dot_ids_never_reach_the_disk(env):
    app, keys, tmp = env
    (tmp / "keep.txt").write_text("safe")
    for store in (storage.get_profile_store(), project_store.get_project_store()):
        for bad in ("..", ".", "", "../profiles"):
            assert store.delete(bad) is False
    c = _signed_in(app, keys.create("Boss", role="admin"))
    assert c.delete("/api/profiles/%2e%2e").status_code in (404, 405)
    assert (tmp / "keep.txt").exists() and (tmp / "profiles").exists()


def test_demo_is_limited(env):
    app, _, _ = env
    c = TestClient(app)
    ask = {"text": "hi", "voice": "warm-woman"}
    assert c.post("/api/demo", json={**ask, "text": "x" * 161}).status_code == 400
    for _ in range(studio_api.DEMO_PER_VISITOR_HOUR):
        assert _finish(c, c.post("/api/demo", json=ask), "/api/demo/")["status"] == "completed"
    assert c.post("/api/demo", json=ask).status_code == 429


def test_khmer_draft_names_do_not_collide(env):
    app, keys, _ = env
    c = _signed_in(app, keys.create("A"))
    pid = c.post("/api/studio/projects", json={"name": "P"}).json()["id"]
    for name, text in (("រឿងទី១", "one"), ("រឿងទី២", "two")):
        c.post(f"/api/studio/projects/{pid}/drafts", json={"name": name, "content": text})
    assert c.get(f"/api/studio/projects/{pid}/drafts/រឿងទី១").json()["content"] == "one"
