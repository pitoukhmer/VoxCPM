"""FastAPI REST backend for VoxCPM TTS service.

Endpoints:
  GET  /health                      - health check
  POST /api/generate                - single TTS generation
  GET  /api/profiles                - list voice profiles
  POST /api/profiles                - create voice profile (multipart)
  DELETE /api/profiles/{id}         - delete voice profile
  GET  /api/profiles/{id}/audio     - stream reference audio
  POST /api/generate-script         - multi-character script -> assembled WAV
  GET  /api/download/{filename}     - download generated file
  GET  /api/themes                  - list available gap themes

The website and studio use studio_api.py, which builds on the helpers here.
"""
import uuid
import logging
import sys
import os
import re
import tempfile
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Header, Security, Depends, Cookie
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from voxcpm.storage import VoiceProfile, get_profile_store
from voxcpm.script_parser import parse_script, THEMES
from voxcpm.audio_assembler import assemble, save_wav
from voxcpm.api_keys import get_api_key_store, APIKey, read_session
from voxcpm.voice_catalog import PRESET_VOICES, get_preset, join_instruction
from voxcpm.anchors import get_anchor_store
from voxcpm.transcribe import clean_transcript, transcribe
from voxcpm.activity import get_activity_store
from voxcpm.metering import Ticket, get_meter
from voxcpm.service import get_config, get_provider, set_provider, SynthesisRequest
from voxcpm.service.providers import VoxCPMProvider, synthesis_slot
from voxcpm.service.validation import (
    ValidationError,
    validate_text,
    validate_upload_extension,
    validate_upload_size,
    validate_reference_audio,
    resolve_within,
    sanitize_filename,
    check_voice_consent,
)
from voxcpm.service.storage_cleanup import cleanup_outputs
from voxcpm.service.logging_utils import new_request_id, log_event, log_error

logger = logging.getLogger(__name__)

_demo = None
_security = HTTPBearer(auto_error=False)
_CONFIG = get_config()
OUTPUT_DIR = Path(_CONFIG.output_dir)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def verify_api_key(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    xi_api_key: Optional[str] = Header(None, alias="xi-api-key"),
    authorization: Optional[HTTPAuthorizationCredentials] = Security(_security),
    koda_session: Optional[str] = Cookie(None),
) -> Optional[APIKey]:
    """Verify API key (ElevenLabs-style).

    Auth posture follows VOXCPM_REQUIRE_AUTH:
      - "auto" (default): open access only while zero keys exist (dev bootstrap),
        required once any key has been created.
      - "true": always required (even with zero keys).
      - "false": never required (tests only; not for exposed deployments).
    """
    store = get_api_key_store()
    require = get_config().require_auth
    if require == "false":
        return None
    if store.count() == 0 and require != "true":
        return None

    candidate = x_api_key or xi_api_key
    if not candidate and authorization and authorization.credentials:
        candidate = authorization.credentials

    if not candidate and koda_session:
        signed_in = read_session(store, koda_session)
        if signed_in:
            return signed_in

    if not candidate:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Provide 'X-API-Key' or 'Authorization: Bearer <key>'.",
        )

    matched = store.verify_and_record(candidate)
    if not matched:
        raise HTTPException(
            status_code=401,
            detail="This access key is not valid or has been switched off.",
        )
    return matched


def optional_api_key(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    xi_api_key: Optional[str] = Header(None, alias="xi-api-key"),
    authorization: Optional[HTTPAuthorizationCredentials] = Security(_security),
    koda_session: Optional[str] = Cookie(None),
) -> Optional[APIKey]:
    """Who is asking, without requiring it. Used by the public voice lists."""
    store = get_api_key_store()
    candidate = x_api_key or xi_api_key or (authorization.credentials if authorization else None)
    if candidate:
        found = store.get_by_key(candidate)
        return found if found and found.is_active else None
    return read_session(store, koda_session)


def require_admin_key(auth: Optional[APIKey] = Depends(verify_api_key)) -> Optional[APIKey]:
    """Key management: a customer's key must never list, reveal or change other keys."""
    if auth is not None and not auth.is_admin:
        raise HTTPException(status_code=403, detail="This key cannot manage access keys.")
    return auth


def owner_of(auth: Optional[APIKey]) -> str:
    return auth.id if auth else "local"


def _is_open_mode() -> bool:
    cfg = get_config()
    return cfg.require_auth == "false" or (cfg.require_auth != "true" and get_api_key_store().count() == 0)


def can_see(item, auth: Optional[APIKey]) -> bool:
    """Shared voices are visible to all; private work only to its owner and admins."""
    if getattr(item, "shared", False):
        return True
    if auth is None:
        return _is_open_mode()
    return auth.is_admin or (bool(item.owner_id) and item.owner_id == auth.id)


def can_edit(item, auth: Optional[APIKey]) -> bool:
    if auth is None:
        return _is_open_mode()
    return auth.is_admin or (bool(item.owner_id) and item.owner_id == auth.id)


def set_demo(demo) -> None:
    """Install the app-built VoxCPMDemo as the active provider (one model instance).

    Retained for backward compatibility with server.py. Wrapping the existing demo
    in VoxCPMProvider keeps inference behavior identical while giving the API a
    uniform provider interface and health reporting.
    """
    global _demo
    _demo = demo
    cfg = get_config()
    provider = VoxCPMProvider(model=cfg.model, device=cfg.device, demo=demo)
    provider.load()
    set_provider(provider)


def _get_demo():
    if _demo is None:
        raise RuntimeError("TTS model not initialized.")
    return _demo


api = FastAPI(title="VoxCPM TTS API", version="1.1.0")
api.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


MAX_SCRIPT_CHARS = 30_000
MAX_SCRIPT_LINES = 300
MAX_STEPS = 50


def parse_limited_script(script: str, theme: str) -> list:
    if len(script) > MAX_SCRIPT_CHARS:
        raise ValidationError("text_too_long", f"Scripts can be up to {MAX_SCRIPT_CHARS:,} characters.", 400)
    lines = parse_script(script, theme=theme)
    if len(lines) > MAX_SCRIPT_LINES:
        raise ValidationError("text_too_long", f"Scripts can have up to {MAX_SCRIPT_LINES} lines.", 400)
    return lines


# Returned to clients for unexpected failures. Details go to the server log only,
# never to the client (they can contain internal file paths).
_INTERNAL_ERROR_MSG = "Audio generation failed. Quote the request_id when reporting this."


@api.exception_handler(ValidationError)
async def _validation_handler(request, exc: ValidationError):
    from fastapi.responses import JSONResponse

    rid = new_request_id()
    log_error("validation_error", rid, exc.code, path=str(request.url.path))
    return JSONResponse(
        status_code=exc.http_status,
        content={"error": {"code": exc.code, "message": exc.message, "request_id": rid}},
    )


@api.get("/health")
async def health():
    """Liveness: the process is up. Does not require the model to be loaded."""
    return {"status": "ok", "model_loaded": _demo is not None}


@api.get("/ready")
def ready():
    """Readiness: the TTS provider is loaded and able to serve requests."""
    from fastapi.responses import JSONResponse

    cfg = get_config()
    try:
        provider = get_provider()
        h = provider.health()
        body = {
            "ready": h.ready,
            "provider": h.name,
            "device": h.device,
            "model": h.model,
            "version": api.version,
        }
        if not h.ready and h.detail:
            body["detail"] = h.detail
        return JSONResponse(status_code=200 if h.ready else 503, content=body)
    except Exception as exc:
        # The reason can contain a path or an address, so it only goes to the log.
        logger.error("provider is not ready: %s: %s", type(exc).__name__, exc)
        return JSONResponse(
            status_code=503,
            content={
                "ready": False,
                "provider": cfg.effective_provider(),
                "detail": "The voice engine could not start. See the server log.",
                "version": api.version,
            },
        )


class KeyCreateRequest(BaseModel):
    name: str = "College Dev Key"


@api.get("/api/keys")
def api_list_keys(auth: Optional[APIKey] = Depends(require_admin_key)):
    store = get_api_key_store()
    return {"keys": store.list_all(expose_full_key=False)}


@api.post("/api/keys")
def api_create_key(req: KeyCreateRequest, auth: Optional[APIKey] = Depends(require_admin_key)):
    store = get_api_key_store()
    created = store.create(name=req.name)
    return {
        "success": True,
        "key": created.to_dict(expose_full_key=True),
        "warning": "Copy this secret key now. For security, full keys are masked afterwards.",
    }


@api.delete("/api/keys/{key_id}")
def api_delete_key(key_id: str, auth: Optional[APIKey] = Depends(require_admin_key)):
    store = get_api_key_store()
    if not store.delete(key_id):
        raise HTTPException(status_code=404, detail="Key not found")
    return {"success": True, "deleted": key_id}


@api.post("/api/keys/{key_id}/toggle")
def api_toggle_key(key_id: str, auth: Optional[APIKey] = Depends(require_admin_key)):
    store = get_api_key_store()
    updated = store.toggle_active(key_id)
    if not updated:
        raise HTTPException(status_code=404, detail="Key not found")
    return {"success": True, "key": updated.to_dict(expose_full_key=False)}


@api.get("/api/keys/{key_id}/reveal")
def api_reveal_key(key_id: str, auth: Optional[APIKey] = Depends(require_admin_key)):
    store = get_api_key_store()
    key_obj = store.get_by_id(key_id)
    if not key_obj:
        raise HTTPException(status_code=404, detail="Key not found")
    return {"id": key_obj.id, "name": key_obj.name, "key": key_obj.key}


class GenerateRequest(BaseModel):
    text: str
    voice: Optional[str] = None                      # Voice name (e.g. "Lila", "Pitou_kh") or UUID
    voice_id: Optional[str] = None                   # Alias for voice
    reference_profile_id: Optional[str] = None       # ID of profile
    control_instruction: Optional[str] = ""
    cfg_value: float = 2.0
    inference_timesteps: int = 10
    denoise: bool = False
    seed: Optional[int] = None


def _resolve_profile(voice_identifier: Optional[str], profile_store, auth: Optional[APIKey] = None):
    """Find voice profile by exact ID, exact Name, or partial Name match."""
    if not voice_identifier:
        return None
    clean = str(voice_identifier).strip()

    # 1. Exact ID
    p = profile_store.load(clean)
    if p and can_see(p, auth):
        return p

    visible = [c for c in profile_store.list_all() if can_see(c, auth)]

    # 2. Case-insensitive exact name
    for candidate in visible:
        if candidate.name.lower() == clean.lower() or candidate.id == clean:
            return candidate

    # 3. Substring name match
    for candidate in visible:
        if clean.lower() in candidate.name.lower():
            return candidate

    return None


def _record(auth: Optional[APIKey], *, kind: str, title: str, voice: str, file: str, characters: int, seconds: float):
    """Add an API call to the key's history and usage. Never fails the request."""
    if auth is None:
        return
    try:
        get_activity_store().record(auth.id, kind=kind, title=title, voice=voice, file=file,
                                    characters=characters, seconds=seconds, source="api")
    except Exception as exc:
        logger.warning("usage not recorded: %s", exc)


def _usable_take(path: str, checked: Optional[set] = None) -> bool:
    """A kept take is checked like a recording before it is sent anywhere."""
    if checked is not None and path in checked:
        return True
    try:
        if not Path(path).is_file() or Path(path).is_symlink():
            return False
        validate_upload_size(Path(path).stat().st_size)
        validate_reference_audio(path)
    except (ValidationError, OSError):
        logger.warning("an anchor recording is unusable; using the voice description instead")
        return False
    if checked is not None:
        checked.add(path)
    return True


def _saved_anchor(store, profile: VoiceProfile, checked: Optional[set] = None) -> str:
    """A locked voice must not silently fall back to a newly invented one."""
    path = store.anchor_path(profile.id)
    if path and _usable_take(path, checked):
        return path
    raise ValidationError(
        "invalid_reference_audio",
        "This voice's kept take is missing or unreadable. Make a new take on the Voices page.",
        409,
    )


def _prepare(req: GenerateRequest, auth: Optional[APIKey] = None, *, checked: Optional[set] = None) -> SynthesisRequest:
    """Check the text and the voice, and turn them into provider parameters. Makes no audio."""
    store = get_profile_store()

    # Validate text (empty / overlong) with a stable error code before any work.
    req.text = validate_text(req.text)

    target_voice = (req.voice or req.voice_id or req.reference_profile_id or "").strip()
    # Ready-made voices have the same ids and the same sound here as in the studio.
    preset = get_preset(target_voice)
    profile = None if preset else _resolve_profile(target_voice, store, auth)

    # An explicitly requested voice (name, voice_id or profile id) that resolves to
    # nothing is a hard error, rather than silently falling back to the default voice.
    if target_voice and profile is None and preset is None:
        raise ValidationError("invalid_speaker", f"Voice '{target_voice[:100]}' not found.", 404)

    ref_audio = None
    transcript = ""
    synthetic = False
    # The request's direction is the style of this line only. A voice with a
    # recording keeps its sound from the recording, so its description is not
    # added: changing the style must never change who is speaking.
    style = req.control_instruction or ""
    ctrl = style
    cfg = req.cfg_value
    steps = int(req.inference_timesteps)
    seed = req.seed

    if preset:
        seed = preset["seed"] if seed is None else seed
        anchor = get_anchor_store().get(preset["id"])
        if anchor and _usable_take(anchor.path, checked):
            ref_audio, transcript, synthetic = anchor.path, anchor.text, True
            seed = anchor.seed if req.seed is None and anchor.seed is not None else seed
        else:
            ctrl = join_instruction(preset["instruction"], style)

    if profile:
        seed = profile.voice_seed if seed is None else seed
        if profile.has_reference_audio:
            ref_audio = store.audio_path(profile.id)
            transcript = profile.reference_text
        elif profile.has_anchor:
            ref_audio = _saved_anchor(store, profile, checked)
            transcript, synthetic = profile.anchor_text, True
        else:
            ctrl = join_instruction(profile.control_instruction, style)
        if profile.cfg_value and req.cfg_value == 2.0:
            cfg = profile.cfg_value
        if profile.inference_timesteps and req.inference_timesteps == 10:
            steps = int(profile.inference_timesteps)

    # Khmer optimization: 8 timesteps runs 20% faster on Apple Silicon MPS with
    # identical perceptual audio quality, ensuring completion well within proxy timeouts.
    is_km = bool(re.search(r"[\u1780-\u17FF]", req.text))
    if is_km:
        if req.inference_timesteps == 10 and (not profile or profile.inference_timesteps == 10):
            steps = 8
        if ref_audio and len(ctrl) > 50:
            ctrl = ctrl.split(",")[0].strip()

    return SynthesisRequest(
        text=req.text,
        control_instruction=ctrl,
        reference_wav_path=ref_audio,
        # Kept in the range the model is used with: extreme values only burn processing time.
        cfg_value=min(max(float(cfg), 0.5), 10.0),
        inference_timesteps=min(max(steps, 1), MAX_STEPS),
        denoise=req.denoise,
        seed=seed,
        language="km" if is_km else None,
        prompt_text=transcript if ref_audio else "",
        synthetic_reference=synthetic,
    )


def _make(syn: SynthesisRequest, ticket: Ticket) -> Tuple[int, np.ndarray, Optional[int]]:
    """Make the audio and add it to the ticket's usage."""
    provider = get_provider()
    syn.job_id, syn.check_cancel = ticket.next_part(), ticket.check_cancel
    with synthesis_slot(provider):
        result = provider.synthesize(syn)
    ticket.add(len(result.audio) / result.sample_rate, result.provider, result.model_version)
    return result.sample_rate, result.audio, result.seed


def _synthesize(req: GenerateRequest, auth: Optional[APIKey], ticket: Ticket) -> Tuple[int, np.ndarray, Optional[int]]:
    return _make(_prepare(req, auth), ticket)


def _synthesize_now(req: GenerateRequest, auth: Optional[APIKey]) -> Tuple[int, np.ndarray, Optional[int]]:
    """For requests that wait for the audio. Invalid requests are refused before they count as usage."""
    syn = _prepare(req, auth)
    with get_meter().request(owner_of(auth), len(syn.text)) as ticket:
        return _make(syn, ticket)


@api.post("/api/generate")
def generate(req: GenerateRequest, auth: Optional[APIKey] = Depends(verify_api_key)):
    rid = new_request_id()
    try:
        sr, wav, seed = _synthesize_now(req, auth)
        out_path = OUTPUT_DIR / f"{uuid.uuid4()}.wav"
        save_wav(wav, sr, str(out_path))
        cleanup_outputs(_CONFIG)
        _record(auth, kind="speech", title=req.text, voice=req.voice or req.voice_id or req.reference_profile_id or "",
                file=out_path.name, characters=len(req.text), seconds=len(wav) / sr)
        log_event("generate", request_id=rid, provider=get_config().effective_provider(), sample_rate=sr, status="ok")
        return {"file": out_path.name, "seed": seed, "sample_rate": sr, "request_id": rid}
    except ValidationError:
        raise
    except Exception as e:
        log_error("generate", rid, "internal_error", detail=type(e).__name__, message=str(e)[:300])
        raise HTTPException(status_code=500, detail={"code": "internal_error", "message": _INTERNAL_ERROR_MSG, "request_id": rid})


@api.post("/api/tts")
def tts_direct(req: GenerateRequest, auth: Optional[APIKey] = Depends(verify_api_key)):
    """Direct audio output endpoint: returns audio/wav file directly in response."""
    rid = new_request_id()
    try:
        sr, wav, seed = _synthesize_now(req, auth)
        out_path = OUTPUT_DIR / f"{uuid.uuid4()}.wav"
        save_wav(wav, sr, str(out_path))
        cleanup_outputs(_CONFIG)
        _record(auth, kind="speech", title=req.text, voice=req.voice or req.voice_id or req.reference_profile_id or "",
                file=out_path.name, characters=len(req.text), seconds=len(wav) / sr)
        log_event("tts", request_id=rid, provider=get_config().effective_provider(), sample_rate=sr, status="ok")
        return FileResponse(
            str(out_path),
            media_type="audio/wav",
            filename="generated_speech.wav",
            headers={"X-Audio-Seed": str(seed), "X-Sample-Rate": str(sr), "X-Request-ID": rid},
        )
    except ValidationError:
        raise
    except Exception as e:
        log_error("tts", rid, "internal_error", detail=type(e).__name__, message=str(e)[:300])
        raise HTTPException(status_code=500, detail={"code": "internal_error", "message": _INTERNAL_ERROR_MSG, "request_id": rid})


# ---------------------------------------------------------------------------
# ElevenLabs Standard Compatibility Endpoints (/v1/voices, /v1/text-to-speech)
# ---------------------------------------------------------------------------

class ElevenLabsTTSRequest(BaseModel):
    text: str
    model_id: Optional[str] = "voxcpm2"
    voice_settings: Optional[dict] = None


@api.get("/v1/voices")
async def list_voices_v1(auth: Optional[APIKey] = Depends(optional_api_key)):
    """ElevenLabs-compatible voices list: the caller's saved voices, then the ready-made ones."""
    store = get_profile_store()
    voices = []
    for p in store.list_all():
        if not can_see(p, auth):
            continue
        voices.append({
            "voice_id": p.id,
            "name": p.name,
            "category": p.voice_preset or "narrative",
            "description": p.description or p.control_instruction,
            "preview_url": f"/api/profiles/{p.id}/audio" if p.has_reference_audio else None,
            "settings": {
                "cfg_value": p.cfg_value,
                "inference_timesteps": p.inference_timesteps,
                "voice_style": p.voice_style
            }
        })
    for preset in PRESET_VOICES:
        voices.append({
            "voice_id": preset["id"],
            "name": preset["name"],
            "category": preset["gender"],
            "description": preset["use"],
            "preview_url": None,
            "settings": {},
        })
    return {"voices": voices}


@api.post("/v1/text-to-speech/{voice_id}")
def tts_elevenlabs_compat(voice_id: str, req: ElevenLabsTTSRequest, auth: Optional[APIKey] = Depends(verify_api_key)):
    """ElevenLabs-compatible text-to-speech endpoint."""
    cfg = 2.0
    steps = 10
    if req.voice_settings:
        cfg = float(req.voice_settings.get("cfg_value", 2.0))
        steps = int(req.voice_settings.get("inference_timesteps", 10))

    gen_req = GenerateRequest(
        text=req.text,
        voice=voice_id,
        cfg_value=cfg,
        inference_timesteps=steps
    )
    return tts_direct(gen_req, auth=auth)


@api.get("/api/profiles")
async def list_profiles(auth: Optional[APIKey] = Depends(optional_api_key)):
    store = get_profile_store()
    return {"profiles": [_profile_view(p, auth) for p in store.list_all() if can_see(p, auth)]}


def _profile_view(p: VoiceProfile, auth: Optional[APIKey]) -> dict:
    """What is said in a person's recording is as private as the recording itself."""
    view = p.to_dict()
    if not can_edit(p, auth):
        view.pop("reference_text", None)
        view.pop("reference_text_source", None)
    return view


@api.post("/api/profiles")
def create_profile(
    name: str = Form(...),
    description: str = Form(""),
    control_instruction: str = Form(""),
    voice_preset: str = Form("Default / Custom"),
    voice_style: str = Form("Standard / Neutral"),
    cfg_value: float = Form(2.0),
    inference_timesteps: int = Form(10),
    consent: bool = Form(False),
    reference_audio: Optional[UploadFile] = File(None),
    reference_text: str = Form("", max_length=2000),
    auth: Optional[APIKey] = Depends(verify_api_key),
):
    """reference_text is exactly what is said in the recording. Left blank, it is filled in
    by speech recognition when the server has it (see voxcpm.transcribe)."""
    store = get_profile_store()
    profile = VoiceProfile.create(
        name=name,
        description=description,
        control_instruction=control_instruction,
        voice_preset=voice_preset,
        voice_style=voice_style,
        cfg_value=cfg_value,
        inference_timesteps=int(inference_timesteps),
        owner_id=auth.id if auth else "",
        shared=auth is None,
    )
    if reference_audio and reference_audio.filename:
        # Voice-cloning consent policy: reference audio requires explicit permission.
        check_voice_consent(has_reference=True, per_request_consent=consent)
        validate_upload_extension(reference_audio.filename)
        # Read at most limit+1 bytes so an oversized upload is rejected without
        # buffering the whole file in memory.
        limit = int(get_config().max_upload_mb * 1024 * 1024)
        data = reference_audio.file.read(limit + 1)
        validate_upload_size(len(data))
        ext = sanitize_filename(reference_audio.filename, "ref").rsplit(".", 1)[-1].lower()
        # Not in OUTPUT_DIR: files there can be downloaded by name.
        with tempfile.NamedTemporaryFile(suffix=f".{ext}") as tmp:
            tmp.write(data)
            tmp.flush()
            validate_reference_audio(tmp.name)  # decode, format and duration check
            typed = clean_transcript(reference_text)
            if typed:
                profile.reference_text, profile.reference_text_source = typed, "typed"
            else:
                heard = transcribe(tmp.name)
                if heard:
                    profile.reference_text, profile.reference_text_source = heard, "auto"
            store.save(profile, tmp.name)
    else:
        store.save(profile)
    return _profile_view(profile, auth)


@api.delete("/api/profiles/{profile_id}")
async def delete_profile(profile_id: str, auth: Optional[APIKey] = Depends(verify_api_key)):
    store = get_profile_store()
    profile = store.load(profile_id)
    if not profile or not can_edit(profile, auth) or not store.delete(profile_id):
        raise HTTPException(status_code=404, detail="Profile not found")
    return {"deleted": profile_id}


@api.get("/api/profiles/{profile_id}/audio")
async def get_profile_audio(profile_id: str, auth: Optional[APIKey] = Depends(verify_api_key)):
    """Reference audio is a real person's recorded voice: auth-gated like other private data."""
    store = get_profile_store()
    profile = store.load(profile_id)
    path = store.audio_path(profile_id) if profile and can_see(profile, auth) else None
    if not path:
        raise HTTPException(status_code=404, detail="No reference audio for this profile")
    return FileResponse(path, media_type="audio/wav")


class ScriptGenerateRequest(BaseModel):
    script: str
    theme: str = "default"
    character_profiles: dict


@api.post("/api/generate-script")
def generate_script_endpoint(req: ScriptGenerateRequest, auth: Optional[APIKey] = Depends(verify_api_key)):
    store = get_profile_store()
    lines = parse_limited_script(req.script, req.theme)

    if not lines:
        raise HTTPException(status_code=400, detail="No dialogue lines found in script.")

    # Reject unknown profile ids up front, before any audio is generated.
    for character, pid in req.character_profiles.items():
        found = store.load(str(pid)) if pid else None
        if pid and (found is None or not can_see(found, auth)):
            raise ValidationError(
                "invalid_speaker", f"Voice profile '{str(pid)[:100]}' for '{str(character)[:50]}' not found.", 404
            )

    # Check every line first, so nothing is made for a script that cannot be finished.
    requests = []
    for line in lines:
        pid = req.character_profiles.get(line.character)
        requests.append(_prepare(GenerateRequest(text=line.text, voice=str(pid) if pid else None), auth))

    rid = new_request_id()
    clips, results, sr = [], [], None
    try:
        with get_meter().request(owner_of(auth), sum(len(r.text) for r in requests)) as ticket:
            for line, syn in zip(lines, requests):
                rate, wav, seed = _make(syn, ticket)
                sr = sr or rate
                clips.append((wav, line.gap_after))
                results.append({"character": line.character, "text": line.text[:60], "status": "ok", "seed": seed})
    except ValidationError:
        raise
    except Exception as e:
        # A missing line must never be hidden behind silence.
        log_error("generate_script", rid, "internal_error", detail=type(e).__name__, message=str(e)[:300])
        raise HTTPException(
            status_code=500, detail={"code": "internal_error", "message": _INTERNAL_ERROR_MSG, "request_id": rid}
        )

    assembled = assemble(clips, sr)
    out_path = OUTPUT_DIR / f"script_{uuid.uuid4()}.wav"
    save_wav(assembled, sr, str(out_path))
    _record(auth, kind="script", title=lines[0].text, voice="", file=out_path.name,
            characters=sum(len(ln.text) for ln in lines), seconds=len(assembled) / sr)

    return {
        "file": out_path.name,
        "lines": results,
        "duration_secs": round(len(assembled) / sr, 2),
    }


@api.get("/api/download/{filename}")
async def download_file(filename: str):
    # Robust traversal protection: resolve strictly within OUTPUT_DIR.
    path = resolve_within(OUTPUT_DIR, filename)
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(str(path), media_type="audio/wav", filename=path.name)


@api.get("/api/themes")
async def list_themes():
    return {"themes": THEMES}
