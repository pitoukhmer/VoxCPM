# VoxCPM Integration — Design (Phase 2)

**Date:** 2026-12-08 · **Scope:** LOCAL preparation only.
**Principle:** smallest clean integration that preserves all existing behavior.

This design is driven by Phase 1 discovery (`voxcpm-discovery.md`) and the user's three decisions:
1. **Public share OFF by default**, opt-in via env.
2. **Gate sensitive endpoints now** (key-management, profile-write, generation).
3. **Proceed autonomously** through implementation + local/mock/MPS validation.

---

## 1. VoxCPM2 capabilities (verified from repo README + local model)

| Fact | Value |
|---|---|
| Model | `openbmb/VoxCPM2`, 2B params, 30 languages, 48 kHz output |
| Python | ≥ 3.10, **< 3.13** (venv is 3.11.13 ✓) |
| PyTorch | ≥ 2.5.0 (have 2.10) |
| Devices | `auto` / `cpu` / `mps` / `cuda` / `cuda:N`; Apple `auto`→MPS |
| VRAM (GPU path) | **~8 GB** for VoxCPM2 |
| CPU inference | Supported but slow for a 2B model; GGUF/llama.cpp-omni is the recommended CPU/edge path |
| Model download | `snapshot_download` (HF) or modelscope; **already present locally (4.6 GB)** — no download needed |
| Voice features | **Voice Design** (text description, no audio), **Controllable Cloning** (reference clip + optional style), **Ultimate Cloning** (reference + transcript). All already wired through `VoxCPMDemo.generate_tts_audio`. |

**Consequence for deployment:** a Hostinger **KVM-2 (no GPU)** cannot run the 2B PyTorch model at usable speed. The VPS plan will therefore run the **web/API layer** on KVM-2 and treat **inference as a separate concern** (GPU host, or GGUF/llama.cpp-omni). Local validation here uses **MPS** (Apple Silicon) for real inference and **mock mode** for everything else.

## 2. What already exists (reuse, do not rebuild)

- FastAPI API, Gradio UI, admin hub, API-key auth, profile/project/key stores, Khmer frontend, device resolver, synchronous generation, existing Docker (GPU).

## 3. What we add (the integration)

### 3.1 Config module — `src/voxcpm/service/config.py`
A single `TTSConfig` dataclass built from environment with safe local defaults; CLI args still override where passed. No secrets stored in it.

| Env var | Default | Meaning |
|---|---|---|
| `TTS_PROVIDER` | `voxcpm` | `voxcpm` or `mock` |
| `TTS_MOCK_MODE` | `false` | Force mock provider (test/CI) |
| `VOXCPM_MODEL` | `openbmb/VoxCPM2` | Model id or local path; prefers local `pretrained_models/VoxCPM2` if present |
| `VOXCPM_DEVICE` | `auto` | `auto`/`cpu`/`mps`/`cuda[:N]` |
| `VOXCPM_DTYPE` | `auto` | Reserved; passed through where supported |
| `VOXCPM_OUTPUT_DIR` | `data/outputs` | Generated audio dir |
| `VOXCPM_MAX_TEXT_LENGTH` | `2000` | Max chars per request (reject above) |
| `VOXCPM_MAX_AUDIO_SECONDS` | `60` | Max reference-audio duration |
| `VOXCPM_MAX_UPLOAD_MB` | `25` | Max reference-audio upload size |
| `VOXCPM_ALLOWED_AUDIO_EXT` | `wav,mp3,flac,m4a,ogg` | Reference upload whitelist |
| `VOXCPM_OUTPUT_RETENTION_HOURS` | `72` | Cleanup age |
| `VOXCPM_MAX_OUTPUT_STORAGE_MB` | `2000` | Cleanup cap |
| `VOXCPM_ENABLE_SHARE` | `false` | Public Gradio tunnel opt-in (was default-on) |
| `VOXCPM_REQUIRE_AUTH` | `auto` | `auto` = open only when 0 keys exist (current behavior); `true` = always require |
| `VOXCPM_VOICE_CONSENT_ACK` | `false` | Operator confirms permission to use reference voices |

### 3.2 Provider abstraction — `src/voxcpm/service/providers/`
- `base.py` — `TTSProvider` ABC: `load()`, `is_ready` / `health()`, `synthesize(SynthesisRequest) -> SynthesisResult`, `sample_rate`, `name`, `device`.
- `voxcpm_provider.py` — `VoxCPMProvider`. **Wraps the existing `VoxCPMDemo`** (constructed from config), loaded once. `synthesize()` delegates to `generate_tts_audio(...)` with validated params. Graceful load failure → `is_ready=False`, health reports the error (no secret/path leakage).
- `mock_provider.py` — `MockTTSProvider`. Deterministic sine tone sized to text length; no torch/model. Lets the full API + tests run with zero model load.
- `__init__.py` — `build_provider(config)` factory; `get_provider()` singleton accessor used by the API.

`SynthesisRequest` carries validated `text, control_instruction, reference_wav_path, prompt_text, cfg_value, inference_timesteps, denoise, seed`. `SynthesisResult` carries `sample_rate, audio (np.ndarray), seed, provider, device, duration_s`.

**Behavior preservation:** for `TTS_PROVIDER=voxcpm`, `VoxCPMProvider` passes exactly what `api.py` passes today (including the Khmer timestep logic, which stays in `api.py`/`app.py`). The provider is a pass-through, so existing output is identical.

### 3.3 API changes — `api.py` (minimal, additive)
- Keep every existing route and response shape.
- Replace the module-global `_demo` usage with `get_provider()` (the VoxCPM provider still holds the same `VoxCPMDemo`). `set_demo()` is retained as a thin shim so `server.py` keeps working.
- Add **`GET /ready`** — readiness: `{ready, provider, device, model, version}` (200 when provider loaded, 503 otherwise). `GET /health` stays as liveness.
- Add a **structured error envelope** via an exception handler: `{error:{code, message, request_id}}`, no stack traces, no secrets. Keep HTTP status codes.
- **Validation** (new `service/validation.py`): reject empty text, text > `VOXCPM_MAX_TEXT_LENGTH`, unknown output format, reference uploads over size/duration/ext/MIME, undecodable audio (ffmpeg/soundfile probe into a temp dir, cleaned up). Invalid speaker id → 404.
- **Download hardening:** resolve requested path and confirm it is within `OUTPUT_DIR` (reject traversal robustly), plus filename sanitisation helper.
- **Auth gating (decision 2):** apply `verify_api_key` (or a new admin dependency) to: `POST/DELETE /api/profiles*`, all `/api/keys*` (especially `/reveal`), `/api/generate-script`. Read-only `/health`, `/ready`, `/api/themes` stay open. `VOXCPM_REQUIRE_AUTH=auto` preserves the "open when 0 keys" dev default.

### 3.4 Storage / cleanup — `service/storage_cleanup.py`
Thin helper over the existing `data/outputs` dir: unique names (already uuid), retention by age (`VOXCPM_OUTPUT_RETENTION_HOURS`) and total-size cap (`VOXCPM_MAX_OUTPUT_STORAGE_MB`), opportunistic cleanup after each generation. No new storage engine; local FS only (object storage explicitly deferred).

### 3.5 Server — `server.py`
- Default share to **off**; enable only if `VOXCPM_ENABLE_SHARE=true` (or explicit `--share`). This flips the risky R1 default per decision 1.
- Startup prints safe info only: provider, device, model id, loaded?, app version.

### 3.6 Queue / async
No new infra (no Redis/Celery). Generation stays **synchronous** for local dev. Add a process-wide **single-flight lock** around model synthesis so concurrent REST calls serialise instead of exhausting RAM/VRAM (matches the Gradio `concurrency_limit=1`). Document the recommended production async design (simple in-process job store following the existing JSON-store pattern, or an external worker) in `voxcpm-operations.md`. No DB migration needed.

### 3.7 Docker (CPU-default)
- `Dockerfile.cpu` — `python:3.11-slim`, ffmpeg + libsndfile, `uv sync`, **non-root** user, healthcheck on `/health`, CMD runs `server.py` with `VOXCPM_DEVICE=cpu`, `TTS_MOCK_MODE` overridable. No NVIDIA requirement.
- `docker-compose.yml` — add a **`cpu`** service (default profile) using `Dockerfile.cpu`, named volumes for `data/` and the model, localhost-bound port, env from `.env`. Keep the existing GPU service under a `gpu` profile (opt-in, documented). Mock mode = set `TTS_MOCK_MODE=true`.
- `.dockerignore` (new), `.env.example` (placeholders only).

### 3.8 Security / secrets
- Add to `.gitignore`: `data/api_keys.json`, `.env`, `data/public_share_url.txt`, `data/profiles/`, `data/projects/`.
- `.env.example` with placeholders only.
- Voice-consent placeholder: profile-create / cloning path checks `VOXCPM_VOICE_CONSENT_ACK` (or per-request `consent=true`) and refuses reference-audio use otherwise, with a clear policy message. No impersonation tooling.
- Logging: structured line with `request_id, provider, device, duration, status, error_code` — never text/keys/headers.

## 4. Files to create

```
src/voxcpm/service/__init__.py
src/voxcpm/service/config.py
src/voxcpm/service/validation.py
src/voxcpm/service/storage_cleanup.py
src/voxcpm/service/logging_utils.py
src/voxcpm/service/providers/__init__.py
src/voxcpm/service/providers/base.py
src/voxcpm/service/providers/voxcpm_provider.py
src/voxcpm/service/providers/mock_provider.py
tests/test_service_config.py
tests/test_providers.py
tests/test_api_endpoints.py
tests/test_validation_security.py
Dockerfile.cpu
.dockerignore
.env.example
docs/voxcpm-operations.md
docs/voxcpm-configuration.md
docs/voxcpm-benchmark.md
docs/voxcpm-local-verification.md
docs/voxcpm-vps-deployment-plan.md
scripts/smoke_test.py
scripts/benchmark.py
```

## 5. Files to modify (surgically)

```
api.py              use get_provider(); add /ready; error envelope; validation; auth gating; safe download
server.py           share off by default; safe startup banner
docker-compose.yml  add cpu (default) + gpu (opt-in) profiles, named volumes, localhost bind
.gitignore          ignore secret/runtime files
```

## 6. Files intentionally NOT modified
`app.py`, `src/voxcpm/core.py`, `src/voxcpm/model/*`, Khmer frontend, `lora_ft_webui.py`, `conf/*`, `pretrained_models/*`, `data/*` contents, upstream README/LICENSE. (Wrap, don't edit.)

## 7. Dependencies
No new runtime dependency is strictly required (FastAPI/soundfile/librosa/ffmpeg already present). Tests use `pytest` + FastAPI `TestClient` (needs `httpx`); install into `.venv` dev extras if missing. `python-multipart` is already implied by existing `UploadFile` routes; verify in Phase 4.

## 8. Local vs VPS modes
- **Local dev (this machine):** `VOXCPM_DEVICE=auto`→MPS for real smoke test; `TTS_MOCK_MODE=true` for fast tests; share off.
- **VPS (later, KVM-2, no GPU):** web/API container CPU-only (mock or CPU provider), real GPU inference delegated to a GPU host or GGUF path. Detailed in `voxcpm-vps-deployment-plan.md` — **plan only, not executed**.

## 9. CPU vs CUDA validation
- CPU + MPS: testable locally. Mock: testable locally. **CUDA: cannot be tested here (no NVIDIA device)** — will be explicitly reported as skipped with a later GPU command.
