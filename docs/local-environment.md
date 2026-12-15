# Local Environment Report (Phase 1)

**Date:** 2026-12-08
**Machine:** developer workstation (LOCAL ONLY — no VPS touched).

No passwords, tokens, keys, cookies, or full env-file contents are printed below.

---

## Hardware

| Item | Value |
|---|---|
| OS | macOS 27.2.1 (build 26B131), Darwin 27.2.0 |
| Architecture | arm64 (Apple Silicon) |
| CPU | **Apple M3 Max**, 14 logical cores |
| RAM | **36 GB** (38,654,705,664 bytes) |
| GPU | Apple M3 Max integrated, **Metal 4** / **MPS** |
| NVIDIA GPU | **None** |
| NVIDIA driver | N/A |
| CUDA | **Not available** (`torch.cuda.is_available() == False`) |
| MPS (Apple) | **Available** (`torch.backends.mps.is_available() == True`) |
| Disk (data volume) | 926 GB total, **~32 GB free (97% used)** ⚠️ |

**Implication:** All GPU/CUDA tests must be marked **skipped — no local CUDA device**. Real inference will run on **MPS (Apple Silicon)** or CPU. The low free disk space is a real constraint: avoid large image builds and accumulating generated audio.

## Toolchain

| Tool | Version | Notes |
|---|---|---|
| Python (project `.venv`) | **3.11.13** | Use this interpreter: `.venv/bin/python`. Stack lives here. |
| Python (system) | 3.13.5 (`/opt/homebrew/bin/python3`) | Do **not** use for this project. |
| pip | 25.1.1 | |
| Node.js | v22.22.0 | Not required by backend; present. |
| Docker | 29.7.2 | Engine available. |
| Docker Compose | v5.4.0 | |
| Git | 2.49.0 | |
| FFmpeg | 7.1.1 | ✅ installed (used for audio validation). |
| conda | not installed | Not used; project uses uv/.venv. |

## Python ML stack (in `.venv`)

| Package | Version |
|---|---|
| torch | 2.10.0 |
| torchaudio | 2.10.0 |
| torchcodec | 0.10.0 |
| transformers | 5.3.0 |
| gradio | 6.9.0 |
| fastapi | 0.135.1 |
| uvicorn | 0.42.0 |
| huggingface_hub | 1.7.1 |
| librosa | 0.11.0 |
| soundfile | 0.13.1 |
| numpy | 2.4.3 |
| voxcpm (editable) | 2.0.3.post22 (this repo) |

## Model assets

- `pretrained_models/VoxCPM2/` — **already downloaded, 4.6 GB total**:
  - `model.safetensors` — 4.3 GB
  - `audiovae.pth` — 359 MB
  - tokenizer/config files.
- **No download required** for local testing. Do not re-download or delete.

## PortAudio / audio libs

- `soundfile` (libsndfile) and `librosa` are installed in `.venv` — sufficient for reading/writing/validating audio without PortAudio.
- `ffmpeg` present system-wide for format conversion and decode validation.
- PortAudio (real-time device I/O) is **not required** for this server (no live mic capture in the server path).

## Virtual environment / container state

- `.venv/` exists (Python 3.11.13) and is the canonical environment — **mandatory** for running the app and tests.
- Docker is installed but the project's current Docker files are **GPU-only** and will not build/run usefully on this Mac (see discovery report R-notes). A CPU profile will be added in Phase 3.

## Missing / notable dependencies

| Dependency | Status | Required? | Action |
|---|---|---|---|
| CUDA / NVIDIA GPU | Absent | Optional (prod GPU only) | Document GPU tests as skipped; provide later command. |
| FFmpeg | Present | Mandatory for audio validation | None. |
| `httpx` / `pytest` for API tests | Verify in Phase 4 | Needed for FastAPI `TestClient` tests | Install into `.venv` if missing (dev extra). |
| Disk headroom | ~32 GB free | — | Enforce output retention; avoid duplicate model copies / large images. |

No OS packages will be installed without explicit approval.
