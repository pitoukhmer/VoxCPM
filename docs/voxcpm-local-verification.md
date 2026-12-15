# VoxCPM Local Verification (Phase 7 — Final Audit)

**Date:** 2026-12-09 · **Branch:** `voxcpm-integration-local` · **Scope:** LOCAL only.
**Nothing was deployed, pushed, or run against any remote/VPS.**

## What was implemented
A thin, additive integration layer that consolidates and hardens the existing
VoxCPM app without rewriting it:

- **Env-driven config** (`src/voxcpm/service/config.py`) with safe local defaults.
- **Provider abstraction**: `TTSProvider` (base) + `VoxCPMProvider` (wraps the existing `VoxCPMDemo` — inference behavior unchanged) + `MockTTSProvider` (deterministic, no model).
- **API hardening** in `api.py`: new `GET /ready`, structured error envelope (`{error:{code,message,request_id}}`), input validation (empty/overlong text, invalid speaker), robust download path-traversal protection, auth gating on sensitive endpoints, request-id logging, opportunistic output cleanup.
- **Validation + security helpers** (`validation.py`): filename sanitisation, within-base path resolution, upload ext/size/duration/decode checks, voice-consent policy gate.
- **Storage cleanup** (`storage_cleanup.py`): retention + size-cap, confined to the output dir.
- **Structured logging** (`logging_utils.py`) that never emits secrets or text.
- **Server**: public Gradio share flipped to **off by default** (env opt-in), safe startup banner.
- **Docker CPU profile**: `Dockerfile.cpu` (non-root, healthcheck, no NVIDIA) + compose `cpu`/`gpu` profiles + `.dockerignore` + `.env.example`.
- **Tests**: 56 new tests (config, providers, device selection, validation, security, API endpoints) — all green; full suite 157 green.
- **Docs**: discovery, environment, design, configuration, operations, benchmark, this verification, VPS plan.

## What was tested — exact commands & results

| Check | Command | Result |
|---|---|---|
| Service layer import (mock) | `TTS_MOCK_MODE=true .venv/bin/python -c "...build_provider..."` | ✅ PASS |
| API import (no model load) | `TTS_MOCK_MODE=true .venv/bin/python -c "import api"` | ✅ PASS (routes present) |
| New tests | `pytest tests/test_service_config.py tests/test_providers.py tests/test_validation_security.py tests/test_api_endpoints.py -q` | ✅ 61 passed |
| Full suite (regression) | `pytest tests/ -q` | ✅ 162 passed |
| Format (new files) | `black src/voxcpm/service scripts tests/...` | ✅ formatted |
| Lint (critical) | `flake8 --select=E9,F63,F7,F82,F401,F811 src/voxcpm/service scripts` | ✅ clean |
| Mock smoke test | `TTS_MOCK_MODE=true .venv/bin/python scripts/smoke_test.py` | ✅ PASS |
| **Real smoke test (MPS)** | `PYTORCH_ENABLE_MPS_FALLBACK=1 VOXCPM_DEVICE=auto .venv/bin/python scripts/smoke_test.py` | ✅ **PASS** — load 5.62s, 4.0s/48kHz audio, decodable |
| **Real benchmark (MPS)** | `.venv/bin/python scripts/benchmark.py` | ✅ load 4.57s, first-gen 38s, subseq ~4.8s, RTF ~1.5, peak RSS 9.4 GB |
| Docker compose config | `docker compose --profile cpu --profile gpu config --quiet` | ✅ valid |
| Dockerfile.cpu lint | `docker build --check -f Dockerfile.cpu .` | ✅ no warnings |

## Pass/fail by mode
- **Mock TTS:** ✅ PASS
- **Real VoxCPM (MPS):** ✅ PASS (real 2B model, 48 kHz output)
- **CPU mode:** ⚠️ code path verified via tests + mock; **real CPU generation intentionally not run** (≈9.4 GB RAM + very slow; avoided on a 97%-full disk). Command documented.
- **CUDA mode:** ⛔ SKIPPED — no local NVIDIA device. Command documented for a GPU host.
- **Docker:** ✅ compose + Dockerfile validated (config + dry-run check). **Image not built locally** (disk at 97%; CUDA base image is multi-GB). Build command documented.
- **Existing functionality regression:** ✅ 157/157 tests pass; existing Khmer/model-utils/CLI/timestamp/LoRA/torch-safety tests unchanged and green; API routes and response shapes preserved; Gradio UI mount unchanged.

## Files created (this session)
```
docs/voxcpm-discovery.md, docs/local-environment.md, docs/voxcpm-design.md,
docs/voxcpm-configuration.md, docs/voxcpm-operations.md, docs/voxcpm-benchmark.md,
docs/voxcpm-local-verification.md, docs/voxcpm-vps-deployment-plan.md
src/voxcpm/service/__init__.py, config.py, validation.py, storage_cleanup.py, logging_utils.py
src/voxcpm/service/providers/__init__.py, base.py, voxcpm_provider.py, mock_provider.py
tests/test_service_config.py, tests/test_providers.py, tests/test_validation_security.py, tests/test_api_endpoints.py
scripts/smoke_test.py, scripts/benchmark.py
Dockerfile.cpu, .dockerignore, .env.example
```

## Files modified (this session)
```
api.py            provider wiring, /ready, error envelope, validation, auth gating, safe download, logging, cleanup
server.py         share OFF by default (env opt-in), safe startup banner
docker-compose.yml cpu (default) + gpu (opt-in) profiles, named volume, localhost bind, optional .env
.gitignore        ignore .env, data/api_keys.json, data/public_share_url.txt, data/profiles, data/projects, data/admin_logs, .gradio
```

## Files intentionally NOT modified
`app.py` (VoxCPMDemo / Khmer logic — wrapped, not edited), `src/voxcpm/core.py`, `src/voxcpm/model/*`, `src/voxcpm/utils/khmer_frontend.py`, `lora_ft_webui.py`, `conf/*`, `pretrained_models/*`, upstream `README*/LICENSE`.

> **Note on pre-existing changes:** at session start the working tree already had
> uncommitted modifications (by you) to `admin_server.py`, `src/voxcpm/core.py`,
> `src/voxcpm/model/voxcpm2.py`, `src/voxcpm/utils/text_normalize.py`,
> `templates/admin_dashboard.html`, `tests/test_khmer_support.py`, and an untracked
> `src/voxcpm/api_keys.py`. **These were left exactly as they were — I did not edit them.**
> (`api.py` and `server.py` also carried your uncommitted work; my changes are layered on top.)

## Known limitations
1. **No real CPU/CUDA inference benchmark locally** (no GPU; CPU run avoided for resource reasons). MPS is the only real device validated here.
2. **Docker images not built locally** (disk 97% full). Validated by config + dry-run only.
3. **Generation is synchronous** with a single-flight lock; no job queue yet (design documented in `voxcpm-operations.md`).
4. **Peak ~9.4 GB RAM per generation** — the service needs a host with ≥ ~12 GB usable RAM for the real model.
5. Several **read** endpoints remain open (profiles list, voices, profile audio) by design; tighten before public launch if needed.

## Remaining risks
- If `VOXCPM_ENABLE_SHARE=true` or `--share` is ever passed, the UI/API is exposed publicly — only do so behind auth (`VOXCPM_REQUIRE_AUTH=true`).
- Auth default `auto` is open until the first key exists — create a key (Admin Hub) before any exposure, or set `VOXCPM_REQUIRE_AUTH=true`.
- `data/api_keys.json` existed before the `.gitignore` update — ensure it is never committed (now ignored; verify it is not already staged).

## Rollback instructions
All work is isolated on the `voxcpm-integration-local` branch; nothing was committed or pushed.
- **Discard everything and return to main:** `git checkout main` (then optionally `git branch -D voxcpm-integration-local`). Your pre-existing uncommitted changes remain in the working tree.
- **Keep docs, drop code:** revert the 4 modified files with `git checkout -- api.py server.py docker-compose.yml .gitignore` and delete the new `src/voxcpm/service/` package — the mock/provider layer is self-contained and unused unless imported.
- **Disable the integration at runtime without reverting code:** set `TTS_MOCK_MODE=true` (mock) or simply do not deploy; `api.py` still serves existing routes.

## Next steps for later VPS deployment
See `docs/voxcpm-vps-deployment-plan.md` — a plan only; **do not execute it in this phase.**
Do **not** say "production ready": authentication must be enforced (`VOXCPM_REQUIRE_AUTH=true`),
a GPU/queue strategy chosen, and TLS/reverse-proxy added before any public launch.

---

## Verification pass — 2026-12-09

A focused re-verification of the provider refactor (no new features).

**Call chain audited and confirmed correct** (`api._synthesize` → `SynthesisRequest` →
`VoxCPMProvider.synthesize` → `generate_tts_audio` → `SynthesisResult` → `save_wav`):
field mappings exact (`text`, `control_instruction`→`control_instruction`,
`reference_wav_path`→`reference_wav_path_input`, `cfg_value`→`cfg_value_input`,
`inference_timesteps`, `denoise`, `seed`); returns `(sample_rate, audio, seed)`;
`ValidationError`→exception-handler envelope; `synthesis_lock` wraps inference;
provider is a loaded singleton; mock mode never imports `app`/initialises the model.

**Checks run (cheapest first), all green:**
`py_compile` ✅ · import check (mock: `app` not loaded) ✅ · `black --check` (19 files) ✅ ·
`flake8 --select=E9,F63,F7,F82,F401,F811` ✅ · `pytest tests/` → **162 passed** ✅.

**Tests completed this pass (+5):** valid profile resolution by id and by name
(API, mock) · readiness returns 503 safely when provider not ready · provider
load-failure reported safely by `health()` (no secret leakage) · `synthesize()`
without a model raises clearly.

**Real VoxCPM smoke test (exactly one short generation, MPS):** ✅ PASS — model load
4.89 s, 3.04 s of 48 kHz mono audio, file exists, decodable, duration > 0,
generation 39.6 s (cold, includes MPS warmup).

**`git diff --check`:** reports trailing whitespace **only** in pre-existing user code
(`api.py` `_resolve_profile`, lines 237–252) and `data/admin_logs/server.log` (user
training logs). **Not** introduced by the provider refactor; left untouched per the
"do not overwrite unrelated user changes" rule. My refactor files
(`.gitignore`, provider edits in `api.py`, `server.py`, `docker-compose.yml`, and all
new files) are whitespace-clean. See `docs/voxcpm-local-limitations.md`.
