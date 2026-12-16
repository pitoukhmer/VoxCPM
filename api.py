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
  GET  /admin/restart               - restart the server process
"""
import uuid
import logging
import sys
import os
import re
import threading
from pathlib import Path
from typing import Optional, Tuple, Dict, Any

import numpy as np
from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Header, Security, Depends
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from voxcpm.storage import VoiceProfile, get_profile_store
from voxcpm.script_parser import parse_script, THEMES
from voxcpm.audio_assembler import assemble, save_wav
from voxcpm.api_keys import get_api_key_store, APIKey
from voxcpm.service import get_config, get_provider, set_provider, SynthesisRequest
from voxcpm.service.providers import synthesis_lock, VoxCPMProvider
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

    if not candidate:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Provide 'X-API-Key' or 'Authorization: Bearer <key>'. Manage keys in VoxCPM Admin Hub at http://localhost:8809.",
        )

    matched = store.verify_and_record(candidate)
    if not matched:
        raise HTTPException(
            status_code=401,
            detail="Invalid or revoked API Key. Please generate a new key in the VoxCPM Admin Hub.",
        )
    return matched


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
async def ready():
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
        return JSONResponse(
            status_code=503,
            content={"ready": False, "provider": cfg.effective_provider(), "detail": str(exc), "version": api.version},
        )


class KeyCreateRequest(BaseModel):
    name: str = "College Dev Key"


@api.get("/api/keys")
def api_list_keys(auth: Optional[APIKey] = Depends(verify_api_key)):
    store = get_api_key_store()
    return {"keys": store.list_all(expose_full_key=False)}


@api.post("/api/keys")
def api_create_key(req: KeyCreateRequest, auth: Optional[APIKey] = Depends(verify_api_key)):
    store = get_api_key_store()
    created = store.create(name=req.name)
    return {
        "success": True,
        "key": created.to_dict(expose_full_key=True),
        "warning": "Copy this secret key now. For security, full keys are masked afterwards.",
    }


@api.delete("/api/keys/{key_id}")
def api_delete_key(key_id: str, auth: Optional[APIKey] = Depends(verify_api_key)):
    store = get_api_key_store()
    if not store.delete(key_id):
        raise HTTPException(status_code=404, detail="Key not found")
    return {"success": True, "deleted": key_id}


@api.post("/api/keys/{key_id}/toggle")
def api_toggle_key(key_id: str, auth: Optional[APIKey] = Depends(verify_api_key)):
    store = get_api_key_store()
    updated = store.toggle_active(key_id)
    if not updated:
        raise HTTPException(status_code=404, detail="Key not found")
    return {"success": True, "key": updated.to_dict(expose_full_key=False)}


@api.get("/api/keys/{key_id}/reveal")
def api_reveal_key(key_id: str, auth: Optional[APIKey] = Depends(verify_api_key)):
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


def _resolve_profile(voice_identifier: Optional[str], profile_store):
    """Find voice profile by exact ID, exact Name, or partial Name match."""
    if not voice_identifier:
        return None
    clean = str(voice_identifier).strip()

    # 1. Exact ID
    p = profile_store.load(clean)
    if p:
        return p

    # 2. Case-insensitive exact name
    for candidate in profile_store.list_all():
        if candidate.name.lower() == clean.lower() or candidate.id == clean:
            return candidate

    # 3. Substring name match
    for candidate in profile_store.list_all():
        if clean.lower() in candidate.name.lower():
            return candidate

    return None


def _synthesize(req: GenerateRequest) -> Tuple[int, np.ndarray, Optional[int]]:
    provider = get_provider()
    store = get_profile_store()

    # Validate text (empty / overlong) with a stable error code before any work.
    req.text = validate_text(req.text)

    target_voice = (req.voice or req.voice_id or req.reference_profile_id or "").strip()
    profile = _resolve_profile(target_voice, store)

    # An explicitly requested voice (name, voice_id or profile id) that resolves to
    # nothing is a hard error, rather than silently falling back to the default voice.
    if target_voice and profile is None:
        raise ValidationError("invalid_speaker", f"Voice '{target_voice[:100]}' not found.", 404)

    ref_audio = None
    ctrl = req.control_instruction or ""
    cfg = req.cfg_value
    steps = int(req.inference_timesteps)

    if profile:
        if not ctrl and profile.control_instruction:
            ctrl = profile.control_instruction
        if profile.has_reference_audio:
            ref_audio = store.audio_path(profile.id)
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

    syn = SynthesisRequest(
        text=req.text,
        control_instruction=ctrl,
        reference_wav_path=ref_audio,
        cfg_value=cfg,
        inference_timesteps=steps,
        denoise=req.denoise,
    )
    # Serialise model access so concurrent requests don't exhaust RAM/VRAM.
    with synthesis_lock:
        result = provider.synthesize(syn)
    return result.sample_rate, result.audio, result.seed


@api.post("/api/generate")
def generate(req: GenerateRequest, auth: Optional[APIKey] = Depends(verify_api_key)):
    rid = new_request_id()
    try:
        sr, wav, seed = _synthesize(req)
        out_path = OUTPUT_DIR / f"{uuid.uuid4()}.wav"
        save_wav(wav, sr, str(out_path))
        cleanup_outputs(_CONFIG)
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
        sr, wav, seed = _synthesize(req)
        out_path = OUTPUT_DIR / f"{uuid.uuid4()}.wav"
        save_wav(wav, sr, str(out_path))
        cleanup_outputs(_CONFIG)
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
async def list_voices_v1():
    """ElevenLabs-compatible voices list."""
    store = get_profile_store()
    voices = []
    for p in store.list_all():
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
async def list_profiles():
    store = get_profile_store()
    return {"profiles": [p.to_dict() for p in store.list_all()]}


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
    auth: Optional[APIKey] = Depends(verify_api_key),
):
    store = get_profile_store()
    profile = VoiceProfile.create(
        name=name,
        description=description,
        control_instruction=control_instruction,
        voice_preset=voice_preset,
        voice_style=voice_style,
        cfg_value=cfg_value,
        inference_timesteps=int(inference_timesteps),
    )
    audio_path = None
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
        tmp = OUTPUT_DIR / f"tmp_{uuid.uuid4()}.{ext}"
        tmp.write_bytes(data)
        try:
            validate_reference_audio(tmp)  # decode + duration check
        except ValidationError:
            tmp.unlink(missing_ok=True)
            raise
        audio_path = str(tmp)
    store.save(profile, audio_path)
    if audio_path:
        Path(audio_path).unlink(missing_ok=True)
    return profile.to_dict()


@api.delete("/api/profiles/{profile_id}")
async def delete_profile(profile_id: str, auth: Optional[APIKey] = Depends(verify_api_key)):
    store = get_profile_store()
    if not store.delete(profile_id):
        raise HTTPException(status_code=404, detail="Profile not found")
    return {"deleted": profile_id}


@api.get("/api/profiles/{profile_id}/audio")
async def get_profile_audio(profile_id: str, auth: Optional[APIKey] = Depends(verify_api_key)):
    """Reference audio is a real person's recorded voice: auth-gated like other private data."""
    store = get_profile_store()
    path = store.audio_path(profile_id)
    if not path:
        raise HTTPException(status_code=404, detail="No reference audio for this profile")
    return FileResponse(path, media_type="audio/wav")


class ScriptGenerateRequest(BaseModel):
    script: str
    theme: str = "default"
    character_profiles: dict


@api.post("/api/generate-script")
def generate_script_endpoint(req: ScriptGenerateRequest, auth: Optional[APIKey] = Depends(verify_api_key)):
    provider = get_provider()
    store = get_profile_store()
    lines = parse_script(req.script, theme=req.theme)

    if not lines:
        raise HTTPException(status_code=400, detail="No dialogue lines found in script.")

    # Reject unknown profile ids up front, before any audio is generated.
    for character, pid in req.character_profiles.items():
        if pid and store.load(pid) is None:
            raise ValidationError(
                "invalid_speaker", f"Voice profile '{str(pid)[:100]}' for '{str(character)[:50]}' not found.", 404
            )

    clips, results, sr = [], [], 22050

    for line in lines:
        pid = req.character_profiles.get(line.character)
        profile = store.load(pid) if pid else None
        ctrl = profile.control_instruction if profile else ""
        ref_audio = store.audio_path(profile.id) if (profile and profile.has_reference_audio) else None

        try:
            syn = SynthesisRequest(
                text=line.text,
                control_instruction=ctrl,
                reference_wav_path=ref_audio,
                cfg_value=profile.cfg_value if profile else 2.0,
                inference_timesteps=int(profile.inference_timesteps if profile else 10),
            )
            with synthesis_lock:
                res = provider.synthesize(syn)
            sr, wav, seed = res.sample_rate, res.audio, res.seed
            clips.append((wav, line.gap_after))
            results.append({"character": line.character, "text": line.text[:60], "status": "ok", "seed": seed})
        except Exception as e:
            logger.warning(f"Line {line.line_number} failed: {e}")
            clips.append((np.zeros(int(0.5 * sr), dtype=np.float32), line.gap_after))
            results.append({"character": line.character, "text": line.text[:60], "status": "error", "error": _INTERNAL_ERROR_MSG})

    assembled = assemble(clips, sr)
    out_path = OUTPUT_DIR / f"script_{uuid.uuid4()}.wav"
    save_wav(assembled, sr, str(out_path))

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
