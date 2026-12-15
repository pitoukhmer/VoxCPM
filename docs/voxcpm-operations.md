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
| Start engine (local, no public tunnel) | `.venv/bin/python server.py --port 8000` |
| Start engine in mock mode | `TTS_MOCK_MODE=true .venv/bin/python server.py --port 8000` |
| Start admin hub + engine | `./start_all.sh 8809` |
| Health / readiness | `curl -s localhost:8000/health` · `curl -s localhost:8000/ready` |

## Docker (local)

| Action | Command |
|---|---|
| Build + start CPU profile | `docker compose --profile cpu up --build` |
| Start in mock mode | `TTS_MOCK_MODE=true docker compose --profile cpu up --build` |
| Start GPU profile (needs NVIDIA) | `docker compose --profile gpu up --build` |
| View logs | `docker compose --profile cpu logs -f` |
| Stop services | `docker compose --profile cpu down` |
| Remove containers only (keep volumes/data) | `docker compose --profile cpu down` (does NOT remove named volumes) |

> ⚠️ `docker compose down -v` **deletes the `voxcpm-data` volume** (profiles, keys, outputs).
> Do not run it without explicit intent — it is destructive.

- CPU container binds to `127.0.0.1:8000` only. For public access, place a reverse proxy (TLS) in front.
- The model is mounted read-only from `./pretrained_models`, not baked into the image (keeps images small; respects the 4.3 GB weights).

## Synchronous vs. asynchronous generation

**Current behavior (local dev): synchronous.** A `POST /api/generate` loads/uses the
model in the request thread and returns when done. A process-wide `synthesis_lock`
serialises model access so concurrent requests queue instead of running multiple 2B
inferences at once (which would exhaust RAM/VRAM — measured peak ~9.4 GB RSS per
generation on MPS, see `voxcpm-benchmark.md`).

This is fine for local testing and low request rates, but a single request can take
tens of seconds (first generation) so it is **not** suitable for high concurrency.

**Recommended production design (not yet built — no new infra added):**
1. **Job model** — `POST /api/generate` enqueues a job and returns `{job_id}`; clients poll `GET /api/jobs/{job_id}` for `queued|running|done|error` + the result URL. A job store can follow the existing JSON-store pattern (like `api_keys.py`/`storage.py`) — no new database required.
2. **Single worker** — one worker process holds the model and drains the queue serially (respecting the ~9.4 GB footprint). Scale by adding worker processes/hosts, each with its own model, behind the API.
3. **Backpressure** — cap queue depth; reject with `429` when full.
4. **Only introduce Redis/Celery/RQ** if you need cross-host queues or persistence beyond a single box. For one VPS, an in-process queue + SQLite/JSON is sufficient and avoids new infrastructure.

The provider abstraction already isolates model access, so moving from sync to a
worker/queue is an additive change in the API layer, not a rewrite.

## Rate limiting & timeouts (placeholders: not implemented)
The project had no rate limiter before this work, so none was added; adding one would mean new
infrastructure. Until then:
- **Rate limiting:** the single-flight `synthesis_lock` is the only throttle; it serialises work
  but does not reject anyone. Before public launch, add per-key limits at the reverse proxy
  (e.g. Nginx `limit_req` or Traefik `RateLimit` middleware) keyed on the `X-API-Key` header, and/or a
  per-key counter in the API returning `429` with the standard error envelope.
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
