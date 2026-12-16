# Koda Voice: current architecture

Inspected 2026-12-16 on branch `voxcpm-staging` at commit `0efcd7e`, before the GPU-worker preparation.
The last section lists what that preparation changed.

## Overview

```
Browser ──HTTPS──> reverse proxy ──> Koda Voice server (FastAPI, port 8000 in the container, 127.0.0.1:8200 on the VPS)
                                        ├─ website + studio (static files from web/dist)
                                        ├─ public API, sign-in, voices, projects, history, jobs
                                        └─ TTS provider: mock | voxcpm (this computer) | remote (GPU worker, not connected)
Admin hub (port 8809) ── runs on the owner's Mac only. It has no login and must never run on the VPS.
```

The KVM 2 is the control plane only. The real model needs about 9.4 GB of memory and cannot run there.

## Entry points and tools

| Item | Where |
|---|---|
| Backend | `server.py` (loads `api.py`, `studio_api.py`, `web_app.py`) |
| Admin hub | `admin_server.py` |
| Original Gradio screen | `app.py`, private use only, no login |
| Frontend | `web/src/main.tsx` (site and studio), `web/src/admin/main.tsx` (admin). React 19, Vite 6, Tailwind 4 |
| Package managers | npm with `web/package-lock.json`; Python with `uv`/pip from `pyproject.toml` (`uv.lock`) |
| Tests | `.venv/bin/python -m pytest`; `cd web && npm run lint` (TypeScript) and `npm run build`. There is no frontend unit-test runner |
| Format and lint | `black` (line length 120, in `pyproject.toml`) and `flake8`. No CI runs them |
| Docker | `Dockerfile.cpu` (staging), `Dockerfile` (CUDA), `docker-compose.yml` with opt-in profiles `cpu` and `gpu` |

## API routes

| Group | Routes | Access |
|---|---|---|
| Health | `GET /health`, `GET /ready` | public |
| Website | `GET /api/site`, `/api/catalog`, `/api/themes`; `POST /api/demo`, `GET /api/demo/{id}` | public, demo is rate limited |
| Sign-in | `GET/POST/DELETE /api/session` | access key, then cookie |
| Studio | `/api/studio/*` (voices, speech, script, jobs, history, audio, usage, projects, drafts, translate) | cookie or key |
| Public API | `POST /api/tts`, `/api/generate`, `/api/generate-script`; `/v1/text-to-speech/{voice_id}` | key or cookie |
| Voices | `GET /api/profiles`, `/v1/voices` (shared voices only without a key); `POST/DELETE /api/profiles`, `GET /api/profiles/{id}/audio` | key or cookie to change or hear |
| Files | `GET /api/download/{filename}` | random file name only, see known limits |
| Keys | `/api/keys*` | admin role only |

## Authentication

- Keys are accepted as `X-API-Key`, `xi-api-key` or `Authorization: Bearer`.
- The studio exchanges the key once for an HTTP-only, SameSite=Lax cookie signed with the key. It is `Secure` behind HTTPS.
  The key is not kept in browser storage, and no key is built into the frontend.
- `VOXCPM_REQUIRE_AUTH`: `true` always, `auto` once a key exists, `false` for tests only.
- Each key is a customer or an admin. Customers see only their own work and shared voices.

## Data and storage

All state is JSON and audio files under `data/` (a Docker volume on the VPS). There is no database.

| Data | Where | Model |
|---|---|---|
| Access keys | `data/api_keys.json` | `APIKey`: id, name, key, role, active, last used |
| Voices | `data/profiles/<id>/` | `VoiceProfile`: id, name, instruction, seed, owner_id, shared, has_reference_audio; audio in `reference.wav` |
| Projects and scripts | `data/projects/<id>/` | `Project`: name, cast, theme, owner_id |
| History and monthly totals | `data/activity/<key id>.json` | last 200 recordings with a 160-character title |
| Audio | `data/outputs/` | deleted after 72 hours or above 2 GB |
| Website settings | `data/site.json` | name, contact link, prices, demo on/off |

## Queue

`src/voxcpm/jobs.py` is an in-process queue: one worker thread, 20 waiting jobs, 3 per customer, with cancel and progress.
Jobs live in memory, so a restart loses unfinished ones. No Redis or Celery is used or needed.

## Providers

`src/voxcpm/service/providers/`: `MockTTSProvider` (test tones) and `VoxCPMProvider` (the model on this computer),
chosen by `TTS_PROVIDER`, with `TTS_MOCK_MODE=true` overriding everything.

## Address and secret search

| Searched for | Found |
|---|---|
| `localhost`, `127.0.0.1` | Container health checks, startup messages, admin hub, Vite's dev proxy, docs. Not in site or studio source |
| Ports 8000 / 8001 / 8200 | 8000 is the container default; 8200 is only the VPS setting; 8001 is not in the code |
| Frontend API base URL | None: every call is a relative path on the page's own address. Code samples used `location.origin` |
| Key headers | Read by `api.py`; in the frontend only in copy-paste samples with a `$KODA_VOICE_KEY` placeholder |
| Hard-coded keys, GPU provider URLs or keys | None |

## Problems found by the inspection

1. With nothing configured, the server started the real model instead of the mock provider.
2. The `cpu` Compose profile also left mock mode off unless the settings file turned it on.
3. `POST /api/generate-script` replaced a failed line with silence and still reported success, and did not check line length.
4. `/ready` could return an internal error message, which may contain a file path.
5. The upload screen offered M4A, which the server cannot decode, so every M4A upload failed.
6. The real-model path logged the first 80 characters of customers' text.
7. The production web build included the admin screens' code, although the VPS never serves the admin page.
8. No monthly limit, audio-length limit or per-job usage record existed.

## Changed by the GPU-worker preparation

All eight problems above are fixed. Also added: the `remote` provider, job usage records in `data/usage/`, limits,
and the public address `https://tts.learnwithkoda.tech` in the frontend. See `gpu-worker-contract.md` and
`gpu-worker-readiness.md`.

## Known limits kept as they were

- `GET /api/download/{filename}` needs no key. File names are random UUIDs, so they cannot be guessed, but anyone given a link can open it until the file expires.
- The demo limit counts by connecting address. Behind a proxy all visitors look like one unless the proxy address is trusted by uvicorn.
