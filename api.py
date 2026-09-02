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
import threading
from pathlib import Path
from typing import Optional

import numpy as np
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from voxcpm.storage import VoiceProfile, get_profile_store
from voxcpm.script_parser import parse_script, THEMES
from voxcpm.audio_assembler import assemble, save_wav

logger = logging.getLogger(__name__)

_demo = None
OUTPUT_DIR = Path("data/outputs")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def set_demo(demo) -> None:
    global _demo
    _demo = demo


def _get_demo():
    if _demo is None:
        raise RuntimeError("TTS model not initialized.")
    return _demo


api = FastAPI(title="VoxCPM TTS API", version="1.0.0")
api.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@api.get("/health")
async def health():
    return {"status": "ok", "model_loaded": _demo is not None}


@api.get("/admin/restart", response_class=None)
async def admin_restart():
    from fastapi.responses import HTMLResponse

    def _do():
        import time
        time.sleep(0.8)
        os.execv(sys.executable, [sys.executable] + sys.argv)

    threading.Thread(target=_do, daemon=True).start()
    return HTMLResponse("""
<html><head><title>Restarting VoxCPM</title></head><body style="font-family:sans-serif;padding:40px">
<h2>♻️ Restarting VoxCPM…</h2>
<p>The server is reloading. This takes about <strong>30–60 seconds</strong> (model must reload).</p>
<p>This page will auto-refresh every 5 s until the app is back.</p>
<script>
  function tryReload() {
    fetch('/health').then(r => r.ok ? location.replace('/') : setTimeout(tryReload, 5000))
                   .catch(() => setTimeout(tryReload, 5000));
  }
  setTimeout(tryReload, 5000);
</script>
</body></html>
""")


class GenerateRequest(BaseModel):
    text: str
    control_instruction: str = ""
    reference_profile_id: Optional[str] = None
    cfg_value: float = 2.0
    inference_timesteps: int = 10


@api.post("/api/generate")
async def generate(req: GenerateRequest):
    try:
        demo = _get_demo()
        store = get_profile_store()
        ref_audio = None
        if req.reference_profile_id:
            ref_audio = store.audio_path(req.reference_profile_id)
        sr, wav, seed = demo.generate_tts_audio(
            text_input=req.text,
            control_instruction=req.control_instruction,
            reference_wav_path_input=ref_audio,
            cfg_value_input=req.cfg_value,
            inference_timesteps=int(req.inference_timesteps),
        )
        out_path = OUTPUT_DIR / f"{uuid.uuid4()}.wav"
        save_wav(wav, sr, str(out_path))
        return {"file": out_path.name, "seed": seed, "sample_rate": sr}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@api.get("/api/profiles")
async def list_profiles():
    store = get_profile_store()
    return {"profiles": [p.to_dict() for p in store.list_all()]}


@api.post("/api/profiles")
async def create_profile(
    name: str = Form(...),
    description: str = Form(""),
    control_instruction: str = Form(""),
    voice_preset: str = Form("Default / Custom"),
    voice_style: str = Form("Standard / Neutral"),
    cfg_value: float = Form(2.0),
    inference_timesteps: int = Form(10),
    reference_audio: Optional[UploadFile] = File(None),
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
        tmp = OUTPUT_DIR / f"tmp_{uuid.uuid4()}.wav"
        tmp.write_bytes(await reference_audio.read())
        audio_path = str(tmp)
    store.save(profile, audio_path)
    if audio_path:
        Path(audio_path).unlink(missing_ok=True)
    return profile.to_dict()


@api.delete("/api/profiles/{profile_id}")
async def delete_profile(profile_id: str):
    store = get_profile_store()
    if not store.delete(profile_id):
        raise HTTPException(status_code=404, detail="Profile not found")
    return {"deleted": profile_id}


@api.get("/api/profiles/{profile_id}/audio")
async def get_profile_audio(profile_id: str):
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
async def generate_script_endpoint(req: ScriptGenerateRequest):
    demo = _get_demo()
    store = get_profile_store()
    lines = parse_script(req.script, theme=req.theme)

    if not lines:
        raise HTTPException(status_code=400, detail="No dialogue lines found in script.")

    clips, results, sr = [], [], 22050

    for line in lines:
        pid = req.character_profiles.get(line.character)
        profile = store.load(pid) if pid else None
        ctrl = profile.control_instruction if profile else ""
        ref_audio = store.audio_path(profile.id) if (profile and profile.has_reference_audio) else None

        try:
            sr, wav, seed = demo.generate_tts_audio(
                text_input=line.text,
                control_instruction=ctrl,
                reference_wav_path_input=ref_audio,
                cfg_value_input=profile.cfg_value if profile else 2.0,
                inference_timesteps=int(profile.inference_timesteps if profile else 10),
            )
            clips.append((wav, line.gap_after))
            results.append({"character": line.character, "text": line.text[:60], "status": "ok", "seed": seed})
        except Exception as e:
            logger.warning(f"Line {line.line_number} failed: {e}")
            clips.append((np.zeros(int(0.5 * sr), dtype=np.float32), line.gap_after))
            results.append({"character": line.character, "text": line.text[:60], "status": "error", "error": str(e)})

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
    if ".." in filename or "/" in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    path = OUTPUT_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(str(path), media_type="audio/wav", filename=filename)


@api.get("/api/themes")
async def list_themes():
    return {"themes": THEMES}
