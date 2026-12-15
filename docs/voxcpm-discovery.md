# VoxCPM Integration — Discovery Report (Phase 1)

**Date:** 2026-12-08
**Scope:** LOCAL preparation only. No VPS, no remote, no deploy.
**Branch:** `voxcpm-integration-local` (created from `main`).

> This report contains **no secret values**. Paths to secret *files* are named so they can be protected, but their contents are never printed.

---

## 1. Summary

This is **not** a greenfield project. It is a fork of the upstream **OpenBMB VoxCPM** repository
that has already been extended locally with a substantial custom application layer:

- A **FastAPI REST API** (`api.py`) with TTS generation, voice profiles, script assembly, API-key auth, and ElevenLabs-compatible endpoints.
- A combined **Gradio UI + API server** (`server.py`) on a single port.
- An **Admin control hub** (`admin_server.py`) that supervises the engine process.
- Persistent **storage abstractions** already present: voice profiles, multi-speaker project store, API keys.
- **Khmer-language** text/audio processing additions (a core custom add-on for this user).
- A **LoRA fine-tuning WebUI** (`lora_ft_webui.py`).
- The **VoxCPM2 model is already downloaded locally** (`pretrained_models/VoxCPM2`, 4.6 GB) — no large download is required for local testing.

Most of the high-level project objectives (TTS API, custom voices, audio output, API access, persistent storage, frontend) **already exist**. The integration work is therefore mostly **consolidation and hardening**, not building from scratch:

1. Introduce a clean **TTSProvider abstraction** (currently the API calls the Gradio `VoxCPMDemo` object directly).
2. Add a **MockTTSProvider** + mock mode so the system is testable without loading a 4.3 GB model.
3. Make device/model/output/limits **environment-driven** (already partly present, but scattered and hardcoded).
4. Add a **readiness** endpoint and structured error envelope.
5. Harden **input/audio validation** and **path-traversal** protection.
6. Provide a **CPU-default Docker profile** (the current Dockerfile is CUDA-only and cannot run on this Mac or on a KVM-2 VPS).
7. Expand **tests** to cover config, provider, validation, security, and regression of existing features.

No framework, database, port, or auth replacement is proposed. Existing behavior is preserved.

---

## 2. Current Architecture

### Language / runtime
- **Python** (single-language backend). `.venv` is **Python 3.11.13**; system `python3` is 3.13.5 (do **not** use system python — the package stack lives in `.venv`).
- Package manager: **uv** (`uv.lock` present) + `pyproject.toml` (setuptools build).

### Backend framework
- **FastAPI** (0.135) served by **uvicorn** (0.42), mounted together with **Gradio** (6.9) in one process via `gr.mount_gradio_app`.

### Frontend
- **Gradio** web UI (`app.py`, ~96 KB, `create_demo_interface`). Mounted at `/`.
- Admin dashboard is server-rendered HTML (`templates/admin_dashboard.html`) served by `admin_server.py`.

### Process topology
| Process | File | Default port | Role |
|---|---|---|---|
| Core engine + UI + API | `server.py` → `api.py` + `app.py` | **8000** | TTS generation, REST API, Gradio UI, API docs |
| Admin hub | `admin_server.py` | **8809** | Start/stop/monitor the engine, manage API keys, view logs |
| LoRA fine-tune UI | `lora_ft_webui.py` | (own) | Fine-tuning workflow |
| Legacy | `app_old.py` | — | Superseded; not wired into `server.py` |

`start_all.sh` launches the admin hub (8809) with `--auto-start`, which in turn spawns the engine (8000). It exports `PYTORCH_ENABLE_MPS_FALLBACK=1` for Apple Silicon.

### The model / inference layer
- `src/voxcpm/core.py` → class `VoxCPM` wraps model loading (`VoxCPMModel` / `VoxCPM2Model`), denoiser (ZipEnhancer), optional LoRA.
- `app.py` → class `VoxCPMDemo` is the app-level wrapper the API actually calls. Key method:
  `generate_tts_audio(text_input, control_instruction, reference_wav_path_input, prompt_text, cfg_value_input, do_normalize, denoise, inference_timesteps, seed) -> (sample_rate, np.ndarray, seed)`.
- Device selection already exists and is correct: `src/voxcpm/model/utils.py::resolve_runtime_device(device, configured)` supports `auto` / `cpu` / `mps` / `cuda[:N]` with clear errors. `auto` prefers CUDA → MPS → CPU.

### Storage (already abstracted)
- `src/voxcpm/storage.py` — `VoiceProfile` dataclass + `ProfileStore` (JSON + reference audio under `data/profiles/<uuid>/`).
- `src/voxcpm/project_store.py` — multi-speaker projects (`data/projects/<uuid>/`).
- `src/voxcpm/api_keys.py` — `APIKeyStore`, thread-safe JSON at `data/api_keys.json`, keys formatted `vox_live_<hex>`, masked for display.
- Generated audio: `data/outputs/*.wav` (git-ignored).

### Auth (already present)
- `api.py::verify_api_key` — accepts `X-API-Key`, `xi-api-key`, or `Authorization: Bearer`. **If no keys exist, access is open** (dev-friendly default). Applied to `/api/generate`, `/api/tts`, `/v1/text-to-speech/*`.

### Queue / background jobs
- No dedicated job queue. Generation is **synchronous**. Gradio's internal queue limits UI concurrency (`queue(max_size=10, default_concurrency_limit=1)`), which effectively serialises model use for the UI path, but the REST endpoints run synchronously in the request thread.

### Tests / lint
- `tests/` (pytest): `test_cli.py`, `test_khmer_frontend.py`, `test_khmer_support.py`, `test_lora_checkpoint_loading.py`, `test_model_utils.py`, `test_timestamps.py`, `test_torch_load_safety.py`, `test_validate.py`. **No API / provider / endpoint tests yet.**
- Lint/format config: **black** (line-length 120), **flake8** declared in `[dev]` extras. No CI workflow beyond upstream `.github/`.

### Docker (present but GPU-only)
- `Dockerfile`: base `nvidia/cuda:12.1.0-cudnn8-runtime-ubuntu22.04`, Python 3.11, `uv sync`, runs `server.py` on 8000.
- `docker-compose.yml`: reserves an **NVIDIA GPU** (`driver: nvidia`, `capabilities:[gpu]`) and sets `NVIDIA_VISIBLE_DEVICES=all`. **Cannot run on this Mac and will not run on a non-GPU KVM-2 VPS.**

---

## 3. Important Directories & Files

```
api.py                     REST API (FastAPI)              [integration point]
server.py                  Combined entrypoint (8000)      [integration point]
admin_server.py            Admin hub (8809)
app.py                     Gradio UI + VoxCPMDemo wrapper   [core inference wrapper]
lora_ft_webui.py           LoRA fine-tune UI
src/voxcpm/core.py         VoxCPM model pipeline
src/voxcpm/model/          voxcpm.py, voxcpm2.py, utils.py (device resolver)
src/voxcpm/storage.py      Voice profile store              [storage abstraction]
src/voxcpm/project_store.py Multi-speaker projects
src/voxcpm/api_keys.py     API key auth store
src/voxcpm/audio_assembler.py / script_parser.py  Script → assembled WAV
src/voxcpm/utils/khmer_frontend.py, text_normalize.py  Khmer add-on
conf/voxcpm_v2/*.yaml      Fine-tune configs
pretrained_models/VoxCPM2/ Local model weights (4.6 GB, git-ignored)
data/                      Runtime state (profiles, projects, outputs, keys, logs)
Dockerfile, docker-compose.yml   GPU-only container (needs CPU profile)
tests/                     pytest suite (no API tests yet)
```

## 4. Existing Services / Commands

- `./start_all.sh [admin_port]` — admin hub + auto-start engine.
- `python server.py --port 8000 --device auto` — engine only (default `--share True`, see risks).
- `python admin_server.py --port 8809 --auto-start` — admin hub.
- `pytest` — existing unit tests.
- `voxcpm` — CLI entrypoint (`voxcpm.cli:main`).

## 5. Existing Ports

| Port | Service | Exposure |
|---|---|---|
| 8000 | Engine (API + UI) | Currently also tunneled publicly by default |
| 8809 | Admin hub | Local |
| (dyn) | LoRA UI | Local |

## 6. Existing Environment Variables

Currently used (set in `start_all.sh` / read ad hoc):
- `PYTORCH_ENABLE_MPS_FALLBACK=1` — needed on Apple Silicon.
- `PYTORCH_MPS_HIGH_WATERMARK_RATIO=0.0`
- `TOKENIZERS_PARALLELISM=false`

There is **no central config module** and **no `.env` / `.env.example`**. Device, model id, output dir, and limits are passed as CLI args or hardcoded (e.g. `OUTPUT_DIR = Path("data/outputs")` in `api.py`; `MAX_TARGET_TEXT_CHARS` in `app.py`). This is the main gap for the "environment-driven configuration" objective.

## 7. Relevant Risks (local)

| # | Risk | Severity | Note |
|---|---|---|---|
| R1 | `server.py` defaults to `--share=True`, creating a **public Gradio tunnel** on every launch (`data/public_share_url.txt`). | High | Exposes an unauthenticated UI/API to the internet from a dev machine. Recommend flipping default to `--no-share` / env-gated. |
| R2 | CORS `allow_origins=["*"]` on the API. | Medium | Fine for dev; document for production tightening. |
| R3 | Auth is **open when zero keys exist**. | Medium | Intentional dev default; must create a key before any exposure. Document as dev-only. |
| R4 | Several endpoints are **unauthenticated**: `/api/profiles` (create/delete/list), `/api/keys*` (incl. `/reveal` which returns full key), `/api/generate-script`, `/api/download`. | High | `/api/keys/{id}/reveal` returning a full secret with no auth is the sharpest issue. Must be admin-gated before any exposure. |
| R5 | `data/api_keys.json` is **not** matched by `.gitignore`. | High | Secret file at risk of being committed. Add to `.gitignore`. |
| R6 | Disk: **only ~32 GB free (97% full)**. | Medium | Model already present (good), but limits Docker image builds and output accumulation. Need output retention/cleanup. |
| R7 | `download_file` traversal check is minimal (`".." in name or "/" in name`). | Medium | Works but brittle; replace with resolve-within-base-dir check. |
| R8 | No GPU locally (Apple M3 Max, Metal/MPS only). | Info | CUDA paths cannot be tested here; must be documented as skipped, not "passed". |
| R9 | Synchronous generation in request thread; concurrent REST calls could contend for the model and RAM. | Medium | Add a single-flight/serialisation guard + document async design for production. |

## 8. Recommended Integration Point

Introduce the provider abstraction as a **thin layer between the API and `VoxCPMDemo`**, not a rewrite:

- New package `src/voxcpm/service/` with `config.py`, `providers/base.py` (`TTSProvider`), `providers/voxcpm_provider.py` (wraps the existing `VoxCPMDemo`), `providers/mock_provider.py`.
- `api.py` keeps its routes but calls the provider via a small accessor (`get_provider()`), replacing direct `_demo.generate_tts_audio(...)` calls. The provider for VoxCPM simply delegates to the already-working `VoxCPMDemo`, so **behavior is unchanged**.
- Config is read once at startup from env (with the existing CLI args still honored).

This keeps the diff small, preserves every existing route and the Gradio UI, and makes mock/test mode possible.

## 9. Files That Should NOT Be Modified (without explicit approval)

- `app.py` — 96 KB Gradio UI + the proven `VoxCPMDemo`/`generate_tts_audio` logic (incl. Khmer handling). Wrap it, don't edit it. (Khmer timestep tuning etc. is custom add-on behavior.)
- `src/voxcpm/core.py`, `src/voxcpm/model/*` — upstream model code; only read.
- `src/voxcpm/utils/khmer_frontend.py`, `text_normalize.py` — custom Khmer add-on; preserve, add regression tests before any change.
- `lora_ft_webui.py`, `conf/*` — fine-tuning; out of scope for this phase.
- `data/**` — runtime state, profiles, projects, keys. Never delete without confirmation.
- `pretrained_models/**` — 4.6 GB weights; never delete/redownload.
- Upstream `README.md`, `LICENSE`, `.github/`.

## 10. Proposed Implementation Plan (detail in `docs/voxcpm-design.md`)

1. **Config module** (`service/config.py`): `TTS_PROVIDER`, `VOXCPM_MODEL`, `VOXCPM_DEVICE`, `VOXCPM_DTYPE`, `VOXCPM_OUTPUT_DIR`, `VOXCPM_MAX_TEXT_LENGTH`, `VOXCPM_MAX_AUDIO_SECONDS`, upload/format limits, `TTS_MOCK_MODE`. Env-driven, CLI still wins where passed.
2. **Provider abstraction**: `TTSProvider` (interface) + `VoxCPMProvider` (delegates to `VoxCPMDemo`, loads once, reports health) + `MockTTSProvider` (deterministic sine, no model).
3. **API hardening**: `/health` (liveness, keep), add `/ready` (readiness: provider loaded?), structured error envelope (code/message/request_id), tighten validation (empty/overlong text, format whitelist, upload size, audio decode/duration), safer download path check.
4. **Security**: add `data/api_keys.json` + `.env` to `.gitignore`; env-gate the public share (default off); document unauthenticated-endpoint hardening; voice-consent policy flag placeholder.
5. **Docker**: add a **CPU-default** `Dockerfile.cpu` + compose profile (no NVIDIA requirement); keep GPU compose as an opt-in profile; add `.dockerignore`, `.env.example`.
6. **Tests**: config, device resolver, mock provider, validation, path traversal, filename sanitisation, health/readiness, error format, plus regression for existing Khmer/model-utils tests (keep green).
7. **Docs**: configuration, operations (sync vs async), benchmark, local verification, VPS deployment plan.

No database migration is required — storage is JSON/file based and already works. (If a future job table is wanted, it would be a new JSON store following the existing pattern, not a new DB engine.)
