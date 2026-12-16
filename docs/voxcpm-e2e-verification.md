# VoxCPM End-to-End Local Verification

**Date:** 2026-12-09 · **Branch:** `voxcpm-integration-local` · **Scope:** LOCAL ONLY.
Nothing remote was touched (no VPS, SSH, Hostinger, DNS, remote repo, or prod DB).
Nothing was committed, staged, or pushed. No secrets or env-file contents are printed.

## Server start command
Documented command (port substituted — see note):
```
PYTORCH_ENABLE_MPS_FALLBACK=1 .venv/bin/python server.py --port 8020 --no-share
```
**Port note:** the documented port **8000 is held by Docker Desktop's backend**
(`com.docker.backend`, running ~3 days — not a VoxCPM process). It was **not** killed.
Verification used the free port **8020** instead; behavior is identical.
Virtual environment confirmed: `.venv/bin/python` = **Python 3.11.13**.

Two servers were exercised:
1. **Mock HTTP server** (fast, no model): `TTS_MOCK_MODE=true .venv/bin/python -m uvicorn api:api --host 127.0.0.1 --port 8020` — to test the API contract cheaply. (`server.py` always wires the real provider via `set_demo`, so the mock path is exercised by launching the API app directly.)
2. **Real server** (documented command above) — for the single MPS generation.

## Discovered routes (from `/openapi.json`)
`GET /health`, `GET /ready`, `POST /api/generate`, `POST /api/tts`,
`POST /api/generate-script`, `GET/POST/DELETE /api/profiles*`, `GET /api/profiles/{id}/audio`,
`GET /api/download/{filename}`, `GET /api/themes`, `GET/POST/DELETE/toggle/reveal /api/keys*`,
`GET /v1/voices`, `POST /v1/text-to-speech/{voice_id}`. (Gradio UI mounted at `/`; `/docs` available.)

## Health endpoint result
`GET /health` → **200** `{"status":"ok","model_loaded":true}` (real server; `false` on the mock launch — liveness only, does not require the model).

## Readiness endpoint result
- Real server: `GET /ready` → **200** `{"ready":true,"provider":"voxcpm","device":"mps","model":"local:VoxCPM2","version":"1.1.0"}`
- Mock server: → **200** `{"ready":true,"provider":"mock","device":"cpu","model":"mock","version":"1.1.0"}`
- When a provider is not loaded, `/ready` → **503** (unit-tested). No secrets/paths in any readiness body.

## Mock API result
- `POST /api/generate` `{"text":"Hello from the mock end to end test."}` → **200** `{"file":"…​.wav","seed":…,"sample_rate":24000,"request_id":"…"}` — accepted, identifier returned.
- `GET /api/download/{file}` → **200** `audio/wav`, 103,724 bytes; decoded **dur=2.160s, 24 kHz, mono** — output accessible via the documented route.
- No internal filesystem path or secret in any response.

## Invalid request results (structured `{error:{code,message,request_id}}`)
- Empty text `"   "` → **400** `empty_text`.
- Invalid profile id `reference_profile_id:"nope-not-real"` → **404** `invalid_speaker` (safe message, no path).
- Unknown voice name via `voice`, `voice_id`, `/v1/text-to-speech/{voice_id}` or a `character_profiles` id in
  `/api/generate-script` → **404** `invalid_speaker` (since 2026-12-16; before that it silently used the default voice).
  An empty or whitespace-only voice still means "default voice".
- Overlong text (500 chars, limit 100) → **400** `text_too_long`.
- Download path traversal `..%2f..%2f..%2fetc%2fpasswd` → **404**, no file contents leaked (`root:` absent).
- **Auth gating confirmed:** with real API keys present and `VOXCPM_REQUIRE_AUTH=auto`, generation returned **401** with a safe message (no secret leak). The validation cases above were then re-run with `VOXCPM_REQUIRE_AUTH=false` (test-only) to exercise the contract past auth.

## Real MPS result
One short request only, via HTTP on the real server:
- `POST /api/generate` `{"text":"This is a short local verification sentence.","inference_timesteps":8}` → **200**, `sample_rate:48000`, `request_id` present.
- **Wall time: 42.3 s** (first request — includes lazy model load + MPS warmup; steady-state ~5 s per `voxcpm-benchmark.md`).
- Download → **200** `audio/wav`, 368,684 bytes; **decoded OK: dur=3.840s, 48 kHz, mono, duration > 0**.
- **Device mode: mps.** Generated audio is git-ignored (`data/outputs/`) and was **not** committed.
- Test run once; not repeated (slow / resource-heavy).

## Docker validation result
- `docker compose --profile cpu --profile gpu config --quiet` → **OK** (both profiles parse; CPU service binds `127.0.0.1:8000`, named volume, model mounted read-only).
- `docker build --check -f Dockerfile.cpu .` (earlier) → **no warnings**.
- **Docker image build SKIPPED.** Reason: local disk is **97% full (~27 GB free)**, which is critically full for a multi-GB ML image (torch + transformers + funasr + gradio layers ≈ 6–10 GB plus build cache). Documented per instruction; not attempted to avoid exhausting the disk. Build command for a machine with headroom: `docker compose --profile cpu build`.

## Full test result
`.venv/bin/python -m pytest tests/ -q` → **162 passed**, 0 failed, 0 errors.
Includes 61 provider/service/API tests (incl. valid profile resolution, readiness-failure safety, provider load-failure safety) and all pre-existing suites (Khmer, CLI, model-utils, timestamps, LoRA, torch-safety).
`git diff --check` (my files): clean except pre-existing trailing whitespace in `api.py` `_resolve_profile` (user code) and `data/admin_logs/server.log` (user logs) — not introduced here, left untouched.

## Remaining limitations
- **Real inference validated on MPS only.** No local NVIDIA/CUDA (device path unit-tested for clean failure). Real CPU inference not benchmarked (≈9.4 GB RAM, slow; skipped on a 97%-full disk). See `voxcpm-local-limitations.md`.
- **Docker image not built locally** (disk). Validated by config + dry-run only — Docker *deployment* is therefore **not** proven, only configuration-valid.
- **Synchronous generation** with a single-flight lock; no async job queue yet (designed, not built).
- **Memory floor ~9.4 GB/generation** → a KVM-2 (8 GB, no GPU) cannot run the real model; CPU VPS inference is **not** validated and must not be assumed suitable.
- `server.py` wires the real provider regardless of `TTS_MOCK_MODE`; to serve mock over HTTP, launch `uvicorn api:api` directly (documented above).

## Ready for a staging VPS deployment?
The **application** passed local end-to-end verification (HTTP health/readiness, mock API
contract, input/auth/traversal safety, one real MPS generation, 162/162 tests). However,
**Docker deployment is not proven** (image never built locally) and the **real inference
backend/queue strategy for a GPU-less KVM-2 is unresolved**. These are deployment-readiness
blockers, not application-correctness defects.

---

## FINAL STATUS: B. NOT READY FOR STAGING VPS DEPLOYMENT

> **Update 2026-12-13:** blockers 1 and 3 are resolved — the CPU image was built and run healthy with
> `VOXCPM_REQUIRE_AUTH=true` enforced by compose (see `voxcpm-docker-verification.md` and
> `voxcpm-autopilot-e2e-report.md`). Blocker 2 (inference backend for a GPU-less KVM-2) remains open.

Blocking issues (only these):
1. **Docker image never built/run locally** — build skipped due to disk at 97%. A real `docker compose --profile cpu build` + container health/smoke check must pass on a host with disk headroom before staging.
2. **No validated inference backend for a GPU-less KVM-2** — real model needs ~9.4 GB RAM/GPU; choose and validate one of: remote GPU host (Option A), mock mode (demo only), or GGUF/llama.cpp-omni CPU path. CPU VPS inference is unmeasured and must not be assumed.
3. **Production auth not yet enforced by config** — staging must set `VOXCPM_REQUIRE_AUTH=true` (and keep `VOXCPM_ENABLE_SHARE=false`) with at least one key provisioned; verified locally only with auth toggled for testing.
