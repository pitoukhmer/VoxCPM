# VoxCPM Docker & Production Auth Local Verification

**Date:** 2026-12-13 · **Branch:** `voxcpm-integration-local` · **Scope:** LOCAL ONLY.
Nothing remote was touched (no VPS, SSH, Hostinger, DNS, remote repo, or production DB).
No Docker volumes were deleted. No real secrets or API keys are printed or committed.

---

## 1. Local Disk & Docker Environment

- **Host disk (`/System/Volumes/Data`):** 926 GiB total, **61 GiB available** (no caches or volumes deleted).
- **Docker Engine:** `29.7.2` · **Docker Compose:** `v5.4.0`
- **Docker Desktop VM resources:** `MemTotal=8,318,976,000` (~7.75 GiB RAM), 14 CPUs, `linux/aarch64` (with `linux/amd64` support matching Hostinger KVM 2 `x86_64`).
- **Port 8000 note:** Host port `8000` is bound by an unrelated container on this Mac. `docker-compose.yml` uses `127.0.0.1:${VOXCPM_PORT:-8000}:8000` so `8000` remains the default while local testing used `VOXCPM_PORT=8020`.

---

## 2. Fixes Applied During Local Docker Verification

1. **`Dockerfile.cpu`:**
   - Installed **CPU-only PyTorch** (`https://download.pytorch.org/whl/cpu`) instead of PyPI CUDA wheels (avoiding ~3.5 GB of unused NVIDIA CUDA 12 libraries on a CPU-only VPS).
   - Added `SETUPTOOLS_SCM_PRETEND_VERSION=1.1.0` so package install succeeds with `.git` excluded by `.dockerignore`.
   - Split PyTorch and remaining requirements into cached BuildKit layers (`--mount=type=cache,target=/root/.cache/uv`, `UV_CONCURRENT_DOWNLOADS=4`).
   - Added missing runtime dependency `deep-translator` required by `app.py` (caught on first container start).
   - Switched container `CMD` to `/app/.venv/bin/python server.py --host 0.0.0.0 --port 8000 --no-share` so `uv run` does not overwrite the CPU-only venv at runtime.
2. **`docker-compose.yml`:**
   - Pinned `voxcpm-cpu` to `platform: linux/amd64` to match the Hostinger KVM 2 (`x86_64`) target.
   - Enforced `VOXCPM_REQUIRE_AUTH=${VOXCPM_REQUIRE_AUTH:-true}` and `VOXCPM_ENABLE_SHARE=false` in both `cpu` and `gpu` profiles.
   - Mapped `127.0.0.1:${VOXCPM_PORT:-8000}:8000`.
3. **`server.py`:**
   - Wired `TTS_MOCK_MODE=true` / `TTS_PROVIDER=mock` to use `MockTTSProvider` without loading the real model while keeping the Gradio UI mounted.
   - Passed `i18n=I18N` and `allowed_paths` to `gr.mount_gradio_app(...)` so Gradio UI labels render in English rather than raw i18n keys.
4. **`tests/test_api_endpoints.py`:**
   - Added `test_production_auth_flow_with_valid_and_invalid_keys` covering `401` on unauthenticated/invalid/revoked keys, `200` on valid `X-API-Key` and `Authorization: Bearer` headers, `VOXCPM_ENABLE_SHARE=false`, and no secret leaks.

---

## 3. Exact Commands Executed & Results

| Check | Command | Result |
|---|---|---|
| Full test suite | `.venv/bin/python -m pytest tests/ -q` | **PASSED** — 163 passed, 0 failed, 0 errors |
| Secret audit (tracked files) | `git grep -n "vox_live_[0-9a-f]\{16,\}"` | **PASSED** — 0 matches; `.env.example` has placeholders only; `.env` & `data/api_keys.json` git-ignored |
| Compose validation | `docker compose --profile cpu --profile gpu config --quiet` | **PASSED** |
| Pull base image (`amd64`) | `docker pull --platform linux/amd64 python:3.11-slim` | **PASSED** |
| Build CPU image | `docker compose --profile cpu build` | **PASSED** — `voxcpm-cpu:latest` built cleanly (**6.59 GB** uncompressed / ~1.4 GB compressed) |
| Start CPU container (mock + auth) | `VOXCPM_PORT=8020 TTS_MOCK_MODE=true VOXCPM_REQUIRE_AUTH=true docker compose --profile cpu up -d --force-recreate` | **PASSED** — container `voxcpm-cpu` started and reported **`Health=healthy`, `Running=true`** |
| Health endpoint | `curl --noproxy '*' -fsS http://127.0.0.1:8020/health` | **PASSED** — `200 OK` `{"status":"ok","model_loaded":false}` |
| Readiness endpoint | `curl --noproxy '*' -fsS http://127.0.0.1:8020/ready` | **PASSED** — `200 OK` `{"ready":true,"provider":"mock","device":"cpu","model":"mock","version":"1.1.0"}` |
| Unauthenticated TTS check | `POST http://127.0.0.1:8020/api/generate` (no key) | **PASSED** — `HTTP 401` |
| Authenticated mock TTS + WAV decode | Temporary local key via `X-API-Key` → `POST /api/generate` → `GET /api/download/{file}` → `wave.open()` decode → key deleted | **PASSED** — `200 OK`, `audio/wav`, 149,804 bytes, **24 kHz, mono, 3.120s** (`duration > 0`), no key leaked |
| Container log secret audit | `docker logs voxcpm-cpu \| grep -E "vox_live_[0-9a-f]{16,}"` | **PASSED** — 0 matches |
| Live browser verification | Chrome on `http://localhost:8020/` & `/ready` | **PASSED** — Gradio UI rendered with resolved English i18n labels, 4 tabs, **0 console errors** |
| Clean container stop | `docker compose --profile cpu down` (no `-v`) | **PASSED** — container stopped cleanly; named volume `voxcpm_voxcpm-data` preserved |

---

## 4. CPU Inference & Memory Assessment

- **Real CPU inference inside Docker:** **SKIPPED (memory safety).**
- **Reason:** Docker Desktop VM has **7.75 GiB RAM** (nearly identical to Hostinger KVM 2's **8 GB RAM**), whereas real VoxCPM2 inference requires ~**9.4 GB RAM** (per `docs/voxcpm-benchmark.md` and `docs/voxcpm-local-limitations.md`). Running the real model inside an 8 GB container risks OOM.
- **Suitability verdict:** The `cpu` Docker profile is **suitable for staging/production API + web UI hosting (mock mode or forwarding jobs to a separate GPU worker) and testing**, and is **NOT suitable for running real VoxCPM2 CPU inference on an 8 GB KVM 2 VPS**.

---

## 5. Final 3-Item Status for Hostinger Staging

1. **Docker image build:** **PASSED** (`voxcpm-cpu:latest`, `linux/amd64`, 6.59 GB uncompressed / ~1.4 GB compressed)
2. **Container health test:** **PASSED** (`Health=healthy`, `/health` 200, `/ready` 200, unauthenticated 401, authenticated mock TTS + WAV decode 200, browser UI 0 console errors, clean shutdown with volumes preserved)
3. **CPU inference:** **SKIPPED** (Docker VM has 7.75 GiB RAM vs ~9.4 GB real VoxCPM2 floor — confirms KVM 2 should host the API/UI layer and offload real TTS generation to an on-demand GPU worker)

**VPS deployment status:** No VPS deployment was performed. Local Docker & production auth prerequisites are now verified for **staging VPS deployment (API/UI + mock or remote-GPU mode)**.
