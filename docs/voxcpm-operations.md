# VoxCPM Operations Guide

How to run, test, and operate the service locally — and the recommended
synchronous-vs-asynchronous design for production.

## Local commands

All commands assume the project `.venv` (Python 3.11) and repo root.

| Action | Command |
|---|---|
| Run tests | `.venv/bin/python -m pytest tests/ -q` |
| Run only new service tests | `.venv/bin/python -m pytest tests/test_service_config.py tests/test_providers.py tests/test_validation_security.py tests/test_api_endpoints.py -q` |
| Format new code (black) | `.venv/bin/python -m black src/voxcpm/service scripts tests` |
| Lint (critical) | `.venv/bin/python -m flake8 --select=E9,F63,F7,F82,F401,F811 src/voxcpm/service scripts` |
| Mock smoke test | `TTS_MOCK_MODE=true .venv/bin/python scripts/smoke_test.py` |
| Real smoke test (MPS) | `PYTORCH_ENABLE_MPS_FALLBACK=1 VOXCPM_DEVICE=auto .venv/bin/python scripts/smoke_test.py` |
| Real smoke test (CPU) | `VOXCPM_DEVICE=cpu .venv/bin/python scripts/smoke_test.py` |
| Benchmark | `TTS_MOCK_MODE=true .venv/bin/python scripts/benchmark.py` (or real: drop the flag + set device) |
| Start engine (local, no public tunnel) | `TTS_BACKEND=voxcpm .venv/bin/python server.py --port 8000` |
| Start engine in mock mode | `.venv/bin/python server.py --port 8000` (the default) |
| Start admin hub + engine | `./start_all.sh 8809` |
| Health / readiness | `curl -s localhost:8000/health` · `curl -s localhost:8000/ready` |

## Docker (local)

| Action | Command |
|---|---|
| Build + start CPU profile (mock) | `docker compose --profile cpu up --build` |
| Start GPU profile (needs NVIDIA) | `docker compose --profile gpu up --build` |
| View logs | `docker compose --profile cpu logs -f` |
| Stop services | `docker compose --profile cpu down` |
| Remove containers only (keep volumes/data) | `docker compose --profile cpu down` (does NOT remove named volumes) |

> ⚠️ `docker compose down -v` **deletes the `voxcpm-data` volume** (profiles, keys, outputs).
> Do not run it without explicit intent — it is destructive.

- CPU container binds to `127.0.0.1:8000` only. For public access, place a reverse proxy (TLS) in front.
- The model is mounted read-only from `./pretrained_models`, not baked into the image (keeps images small; respects the 4.3 GB weights).

## How audio is generated

- The studio and the home page demo use background jobs (`src/voxcpm/jobs.py`): `queued`, `running`, `completed`, `failed`
  or `cancelled`. `MAX_CONCURRENT_JOBS` sets how many run at once.
- Other apps can use the ready-made voices: `GET /v1/voices` lists them after the saved voices, and their ids (such as `warm-woman`) work as `voice` or `{voice_id}`.
- API calls (`/api/tts`, `/api/generate`, `/api/generate-script`, `/v1/text-to-speech/*`) wait for the audio.
- On this computer a `synthesis_lock` lets only one piece of audio be made at a time, because each one needs about 9.4 GB
  (see `voxcpm-benchmark.md`). A GPU worker uses `GPU_WORKER_MAX_CONCURRENCY` instead.
- Jobs live in memory. A restart loses unfinished jobs; saved audio, history and usage stay.
- Redis or Celery is not needed for a single server.

## Limits, usage records and timeouts

- **Limits** (`MAX_TEXT_LENGTH`, `MAX_AUDIO_SECONDS`, `MAX_JOBS_PER_USER`, `MONTHLY_AUDIO_SECONDS`) are checked before any
  audio is made. See `voxcpm-configuration.md`. Audio and monthly limits are off until you set them.
- **Usage records** are in `data/usage/<YYYY-MM>.jsonl`, one line per accepted request or job, without text or keys.
  Audio made before a script failed or was stopped counts too, because it used the engine.
- All visitors of the home page demo count as one customer (`demo`) for these limits.
- There is no limit on requests per second. Add one at the reverse proxy before public launch.
- **Timeouts:** generation has no in-process timeout (PyTorch inference cannot be safely
  interrupted mid-step). Bound it from outside: set the reverse proxy read timeout (for example 120 s)
  and keep `VOXCPM_MAX_TEXT_LENGTH` short. The async job design above removes long-held HTTP
  requests entirely.

## Storage & cleanup
- Generated audio: `data/outputs/<uuid>.wav`, unique names, served only via `/api/download/{filename}` which resolves strictly inside the output dir (traversal blocked).
- `cleanup_outputs()` runs opportunistically after each generation: deletes managed artifacts older than `VOXCPM_OUTPUT_RETENTION_HOURS`, then enforces `VOXCPM_MAX_OUTPUT_STORAGE_MB` (oldest-first). It only touches generated artifact suffixes in the output dir — never profiles, projects, or keys.

## Logging & observability
- Structured key=value lines per request: `event, request_id, provider, device, sample_rate, status, error_code`. Text, keys, and auth headers are never logged.
- `/health` = liveness (process up). `/ready` = readiness (provider loaded; 503 until then). Neither exposes secrets or private paths.
