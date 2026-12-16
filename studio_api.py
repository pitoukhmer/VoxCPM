"""Endpoints behind the Koda Voice website and studio.

Builds on api.py (auth, voice lookup, synthesis). Generation runs as background
jobs so long scripts survive proxy timeouts and the page can show progress.
"""

import io
import re
import time
import uuid
from collections import deque
from typing import Any, Deque, Dict, List, Optional
from urllib.parse import quote

import soundfile as sf
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import api as core
from voxcpm.activity import get_activity_store
from voxcpm.api_keys import APIKey, SESSION_SECONDS, make_session
from voxcpm.audio_assembler import assemble_with_timings, generate_srt, save_wav
from voxcpm.jobs import Job, QueueFull, jobs
from voxcpm.metering import Ticket, get_meter
from voxcpm.project_store import Project, get_project_store
from voxcpm.script_parser import THEMES, get_characters
from voxcpm.service import get_config
from voxcpm.service.storage_cleanup import cleanup_outputs
from voxcpm.service.validation import ValidationError, resolve_within, validate_text
from voxcpm.site_settings import load_site
from voxcpm.storage import VoiceProfile, get_profile_store
from voxcpm.voice_catalog import (
    LANGUAGE_IDS, LANGUAGES, PRESET_VOICES, QUALITY_STEPS, STYLES, get_preset, join_instruction, style_instruction,
)

router = APIRouter()
Auth = Optional[APIKey]

MAX_SCRIPT_CHARS = core.MAX_SCRIPT_CHARS
DEMO_MAX_CHARS = 160
DEMO_PER_VISITOR_HOUR = 5
DEMO_TOTAL_HOUR = 60


_owner = core.owner_of


def _submit(owner: str, total: int, work, characters: int) -> Dict[str, Any]:
    try:
        return jobs.view(jobs.submit(owner, total, work, characters))
    except QueueFull:
        raise ValidationError("busy", "Other audio is still being made. Please wait for it to finish.", 429)


# ── Website ────────────────────────────────────────────────────────────────

@router.get("/api/site")
def site_info():
    cfg = get_config()
    return {**load_site(), "test_mode": cfg.effective_provider() == "mock",
            "max_text_length": cfg.text_limit(), "demo_max_chars": DEMO_MAX_CHARS}


@router.get("/api/catalog")
def catalog():
    hidden = {"instruction", "seed"}
    return {
        "voices": [{k: v for k, v in p.items() if k not in hidden} for p in PRESET_VOICES],
        "styles": [{k: v for k, v in s.items() if k not in hidden} for s in STYLES],
        "languages": LANGUAGES,
        "themes": THEMES,
    }


class DemoRequest(BaseModel):
    text: str
    voice: str


_demo_calls: Dict[str, Deque[float]] = {}


def _check_demo_limit(visitor: str) -> None:
    now = time.time()
    for key in list(_demo_calls):
        calls = _demo_calls[key]
        while calls and now - calls[0] > 3600:
            calls.popleft()
        if not calls:
            del _demo_calls[key]
    everyone = sum(len(c) for c in _demo_calls.values())
    if len(_demo_calls.get(visitor, ())) >= DEMO_PER_VISITOR_HOUR or everyone >= DEMO_TOTAL_HOUR:
        raise ValidationError("demo_limit", "The free demo is resting. Please try again later, or sign in.", 429)
    _demo_calls.setdefault(visitor, deque()).append(now)


@router.post("/api/demo")
def demo(req: DemoRequest, request: Request):
    if not load_site()["demo_enabled"]:
        raise ValidationError("demo_off", "The demo is turned off.", 403)
    text = validate_text(req.text)
    if len(text) > DEMO_MAX_CHARS:
        raise ValidationError("text_too_long", f"The demo takes up to {DEMO_MAX_CHARS} characters.", 400)
    preset = get_preset(req.voice)
    if not preset:
        raise ValidationError("invalid_speaker", "Choose one of the demo voices.", 404)
    _check_demo_limit(request.client.host if request.client else "unknown")

    def work(job: Job):
        job.step(0)
        return _speak_to_file(core.GenerateRequest(
            text=text, control_instruction=preset["instruction"], seed=preset["seed"]), None, job.ticket)

    return _submit("demo", 1, work, len(text))


@router.get("/api/demo/{job_id}")
def demo_status(job_id: str):
    job = jobs.get(job_id, "demo")
    if not job:
        raise HTTPException(404, "Not found")
    return jobs.view(job)


# ── Sign in with an access key ─────────────────────────────────────────────

class SignInRequest(BaseModel):
    key: str


def _who(auth: Auth) -> Dict[str, Any]:
    if auth is None:
        return {"name": "This computer", "role": "admin", "open": True, "masked_key": "", "since": ""}
    return {"name": auth.name, "role": auth.role, "open": False, "masked_key": auth.masked_key,
            "since": auth.created_at, "requests": auth.usage_count}


@router.get("/api/session")
def session(auth: Auth = Depends(core.verify_api_key)):
    if auth:
        core.get_api_key_store().touch(auth.id)
    return _who(auth)


@router.post("/api/session")
def sign_in(req: SignInRequest, request: Request, response: Response):
    key = core.get_api_key_store().get_by_key(req.key)
    if not key or not key.is_active:
        raise ValidationError("invalid_key", "That access key is not valid. Check it and try again.", 401)
    core.get_api_key_store().touch(key.id)
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie("koda_session", make_session(key), max_age=SESSION_SECONDS, httponly=True,
                        samesite="lax", secure=https, path="/")
    return _who(key)


@router.delete("/api/session")
def sign_out(response: Response):
    response.delete_cookie("koda_session", path="/")
    return {"ok": True}


# ── Voices ─────────────────────────────────────────────────────────────────

def _voice_view(p: VoiceProfile, auth: Auth) -> Dict[str, Any]:
    return {"id": p.id, "name": p.name, "description": p.description, "instruction": p.control_instruction,
            "cloned": p.has_reference_audio, "editable": core.can_edit(p, auth)}


@router.get("/api/studio/voices")
def voices(auth: Auth = Depends(core.verify_api_key)):
    return {"voices": [_voice_view(p, auth) for p in get_profile_store().list_all() if core.can_see(p, auth)]}


class VoiceUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=80)
    description: Optional[str] = Field(None, max_length=300)
    instruction: Optional[str] = Field(None, max_length=500)


@router.patch("/api/studio/voices/{voice_id}")
def update_voice(voice_id: str, req: VoiceUpdate, auth: Auth = Depends(core.verify_api_key)):
    store = get_profile_store()
    profile = store.load(voice_id)
    if not profile or not core.can_edit(profile, auth):
        raise HTTPException(404, "Voice not found")
    if req.name is not None:
        profile.name = req.name.strip() or profile.name
    if req.description is not None:
        profile.description = req.description
    if req.instruction is not None:
        profile.control_instruction = req.instruction
    store.save(profile)
    return _voice_view(profile, auth)


# ── Speech ─────────────────────────────────────────────────────────────────

def _request_for(voice: Optional[str], text: str, auth: Auth, style: str = "", instruction: str = "",
                 quality: str = "balanced") -> "tuple[core.GenerateRequest, str]":
    """Turn a studio choice (ready-made or saved voice) into a synthesis request."""
    steps = QUALITY_STEPS.get(quality, 10)
    tone = join_instruction(style_instruction(style), instruction)
    preset = get_preset(voice)
    if preset:
        return core.GenerateRequest(
            text=text, control_instruction=join_instruction(preset["instruction"], tone), seed=preset["seed"],
            inference_timesteps=steps), preset["name"]
    profile = get_profile_store().load(voice or "")
    if not profile or not core.can_see(profile, auth):
        raise ValidationError("invalid_speaker", "That voice is no longer available. Choose another one.", 404)
    return core.GenerateRequest(
        text=text, voice=profile.id, control_instruction=join_instruction(profile.control_instruction, tone),
        seed=profile.voice_seed, inference_timesteps=steps), profile.name


def _speak_to_file(req: "core.GenerateRequest", auth: Auth, ticket: Ticket) -> Dict[str, Any]:
    sr, wav, _ = core._synthesize(req, auth, ticket)
    out = core.OUTPUT_DIR / f"{uuid.uuid4()}.wav"
    save_wav(wav, sr, str(out))
    cleanup_outputs(get_config())
    return {"file": out.name, "seconds": round(len(wav) / sr, 2)}


class SpeechRequest(BaseModel):
    text: str
    voice: str
    style: str = "neutral"
    instruction: str = Field("", max_length=500)
    quality: str = "balanced"


@router.post("/api/studio/speech")
def speech(req: SpeechRequest, auth: Auth = Depends(core.verify_api_key)):
    text = validate_text(req.text)
    gen, voice_name = _request_for(req.voice, text, auth, req.style, req.instruction, req.quality)

    def work(job: Job):
        job.step(0)
        made = _speak_to_file(gen, auth, job.ticket)
        core.get_api_key_store().touch(_owner(auth))
        return get_activity_store().record(_owner(auth), kind="speech", title=text, voice=voice_name,
                                           file=made["file"], characters=len(text), seconds=made["seconds"])

    return _submit(_owner(auth), 1, work, len(text))


@router.get("/api/studio/jobs/{job_id}")
def job_status(job_id: str, auth: Auth = Depends(core.verify_api_key)):
    job = jobs.get(job_id, _owner(auth))
    if not job:
        raise HTTPException(404, "Not found")
    return jobs.view(job)


@router.delete("/api/studio/jobs/{job_id}")
def cancel_job(job_id: str, auth: Auth = Depends(core.verify_api_key)):
    job = jobs.get(job_id, _owner(auth))
    if not job:
        raise HTTPException(404, "Not found")
    jobs.cancel(job)
    return jobs.view(job)


# ── Scripts with several characters ────────────────────────────────────────

class ScriptRequest(BaseModel):
    script: str
    theme: str = "default"
    cast: Dict[str, str] = {}
    title: str = Field("", max_length=160)
    quality: str = "balanced"


def _parse(req: ScriptRequest):
    return core.parse_limited_script(req.script, req.theme)


@router.post("/api/studio/script/parse")
def script_parse(req: ScriptRequest, auth: Auth = Depends(core.verify_api_key)):
    lines = _parse(req)
    counts: Dict[str, int] = {}
    for ln in lines:
        counts[ln.character] = counts.get(ln.character, 0) + 1
    return {"characters": [{"name": c, "lines": counts[c]} for c in get_characters(lines)], "lines": len(lines)}


@router.post("/api/studio/script")
def script_generate(req: ScriptRequest, auth: Auth = Depends(core.verify_api_key)):
    lines = _parse(req)
    if not lines:
        raise ValidationError("empty_text", "The script has no lines to speak yet.", 400)
    missing = [c for c in get_characters(lines) if not req.cast.get(c)]
    if missing:
        raise ValidationError("missing_voice", f"Choose a voice for: {', '.join(missing)}.", 400)
    # Resolve every line before any audio is made, so mistakes surface immediately.
    requests = [_request_for(req.cast[ln.character], validate_text(ln.text), auth, quality=req.quality)[0]
                for ln in lines]

    def work(job: Job):
        clips, rate = [], None
        for i, (ln, gen) in enumerate(zip(lines, requests)):
            job.step(i, ln.character)
            sr, wav, _ = core._synthesize(gen, auth, job.ticket)
            rate = rate or sr
            clips.append((wav, ln.gap_after))
        job.step(len(lines))
        audio, timings = assemble_with_timings(clips, rate)
        out = core.OUTPUT_DIR / f"script_{uuid.uuid4()}.wav"
        save_wav(audio, rate, str(out))
        cleanup_outputs(get_config())
        cues = [{"who": ln.character, "text": ln.text, "start": round(a, 3), "end": round(b, 3)}
                for ln, (a, b) in zip(lines, timings)]
        core.get_api_key_store().touch(_owner(auth))
        return get_activity_store().record(
            _owner(auth), kind="script", title=req.title or lines[0].text,
            voice=", ".join(get_characters(lines))[:120], file=out.name,
            characters=sum(len(ln.text) for ln in lines), seconds=len(audio) / rate, cues=cues)

    return _submit(_owner(auth), len(lines), work, sum(len(r.text) for r in requests))


# ── History, downloads, usage ──────────────────────────────────────────────

def _available(item: Dict[str, Any]) -> bool:
    return (core.OUTPUT_DIR / item["file"]).is_file()


@router.get("/api/studio/history")
def history(auth: Auth = Depends(core.verify_api_key)):
    items = get_activity_store().items(_owner(auth))
    return {"items": [{**{k: v for k, v in i.items() if k != "cues"}, "subtitles": bool(i.get("cues")),
                       "available": _available(i)} for i in items],
            "keep_hours": get_config().output_retention_hours}


@router.delete("/api/studio/history/{item_id}")
def delete_history(item_id: str, auth: Auth = Depends(core.verify_api_key)):
    item = get_activity_store().remove(_owner(auth), item_id)
    if not item:
        raise HTTPException(404, "Not found")
    resolve_within(core.OUTPUT_DIR, item["file"]).unlink(missing_ok=True)
    return {"ok": True}


@router.get("/api/studio/audio/{item_id}")
def audio(item_id: str, format: str = "wav", download: bool = False, auth: Auth = Depends(core.verify_api_key)):
    item = get_activity_store().get(_owner(auth), item_id)
    if not item:
        raise HTTPException(404, "Not found")
    stem = re.sub(r"[^\wក-៿-]+", "-", item["title"])[:40].strip("-") or "koda-voice"

    def headers(ext: str) -> Dict[str, str]:
        how = "attachment" if download else "inline"
        return {"Content-Disposition": f"{how}; filename=\"koda-voice.{ext}\"; filename*=UTF-8''{quote(stem)}.{ext}"}

    if format == "srt":
        cues = item.get("cues") or []
        if not cues:
            raise HTTPException(404, "No subtitles for this audio")
        srt = generate_srt([c["who"] for c in cues], [c["text"] for c in cues], [(c["start"], c["end"]) for c in cues])
        return Response(srt, media_type="application/x-subrip; charset=utf-8", headers=headers("srt"))
    if not _available(item):
        raise HTTPException(410, "This audio has expired")
    path = resolve_within(core.OUTPUT_DIR, item["file"])
    if format == "mp3":
        data, rate = sf.read(str(path), dtype="float32")
        buf = io.BytesIO()
        sf.write(buf, data, rate, format="MP3")
        return Response(buf.getvalue(), media_type="audio/mpeg", headers=headers("mp3"))
    return FileResponse(str(path), media_type="audio/wav", headers=headers("wav"))


@router.get("/api/studio/usage")
def usage(auth: Auth = Depends(core.verify_api_key)):
    cfg = get_config()
    return {**get_activity_store().usage(_owner(auth)),
            "limits": {"monthly_seconds": cfg.monthly_audio_seconds,
                       "used_seconds": get_meter().used_this_month(_owner(auth)),
                       "request_seconds": cfg.max_generated_seconds, "text_length": cfg.text_limit(),
                       "jobs": cfg.max_jobs_per_user}}


# ── Projects and saved scripts ─────────────────────────────────────────────

def _project(pid: str, auth: Auth) -> Project:
    project = get_project_store().load(pid)
    if not project or not core.can_edit(project, auth):
        raise HTTPException(404, "Project not found")
    return project


def _project_view(p: Project) -> Dict[str, Any]:
    drafts = [d for d in get_project_store().list_drafts(p.id) if not d.startswith("_")]
    return {"id": p.id, "name": p.name, "description": p.description, "theme": p.theme, "cast": p.cast,
            "created_at": p.created_at, "drafts": drafts}


class ProjectRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=80)
    description: Optional[str] = Field(None, max_length=300)
    theme: Optional[str] = None
    cast: Optional[Dict[str, str]] = None


@router.get("/api/studio/projects")
def projects(auth: Auth = Depends(core.verify_api_key)):
    return {"projects": [_project_view(p) for p in get_project_store().list_all() if core.can_edit(p, auth)]}


@router.post("/api/studio/projects")
def create_project(req: ProjectRequest, auth: Auth = Depends(core.verify_api_key)):
    if not (req.name or "").strip():
        raise ValidationError("empty_name", "Give the project a name.", 400)
    project = Project.create(name=req.name.strip(), description=(req.description or "").strip(),
                             theme=req.theme if req.theme in THEMES else "default",
                             owner_id=auth.id if auth else "")
    return _project_view(get_project_store().save(project))


@router.patch("/api/studio/projects/{pid}")
def update_project(pid: str, req: ProjectRequest, auth: Auth = Depends(core.verify_api_key)):
    project = _project(pid, auth)
    if req.name is not None:
        project.name = req.name.strip() or project.name
    if req.description is not None:
        project.description = req.description.strip()
    if req.theme in THEMES:
        project.theme = req.theme
    if req.cast is not None:
        project.cast = req.cast
    return _project_view(get_project_store().save(project))


@router.delete("/api/studio/projects/{pid}")
def delete_project(pid: str, auth: Auth = Depends(core.verify_api_key)):
    _project(pid, auth)
    get_project_store().delete(pid)
    return {"ok": True}


class DraftRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    content: str = Field(..., max_length=MAX_SCRIPT_CHARS)


@router.post("/api/studio/projects/{pid}/drafts")
def save_draft(pid: str, req: DraftRequest, auth: Auth = Depends(core.verify_api_key)):
    _project(pid, auth)
    return {"name": get_project_store().save_draft(pid, req.name, req.content)}


@router.get("/api/studio/projects/{pid}/drafts/{name}")
def load_draft(pid: str, name: str, auth: Auth = Depends(core.verify_api_key)):
    _project(pid, auth)
    content = get_project_store().load_draft(pid, name)
    if content is None:
        raise HTTPException(404, "Script not found")
    return {"name": name, "content": content}


@router.delete("/api/studio/projects/{pid}/drafts/{name}")
def delete_draft(pid: str, name: str, auth: Auth = Depends(core.verify_api_key)):
    _project(pid, auth)
    if not get_project_store().delete_draft(pid, name):
        raise HTTPException(404, "Script not found")
    return {"ok": True}


# ── Translation (Google Translate through deep-translator) ─────────────────

class TranslateRequest(BaseModel):
    text: str
    target: str


@router.post("/api/studio/translate")
def translate(req: TranslateRequest, auth: Auth = Depends(core.verify_api_key)):
    text = validate_text(req.text)
    if req.target not in LANGUAGE_IDS:
        raise ValidationError("invalid_language", "Choose a language from the list.", 400)
    try:
        from deep_translator import GoogleTranslator

        translator = GoogleTranslator(source="auto", target=req.target)
        out: List[str] = [(translator.translate(p) or p) if p.strip() else "" for p in text.split("\n")]
    except Exception as exc:
        core.logger.warning("translation failed: %s", type(exc).__name__)
        raise ValidationError("translate_failed", "Translation is not available right now. Please try again.", 502)
    return {"text": "\n".join(out)}
