# VoxCPM Service Configuration

All configuration is environment-driven (read by `src/voxcpm/service/config.py`).
Copy `.env.example` → `.env` (git-ignored) and adjust. CLI flags on `server.py`
override where explicitly passed. **No secrets belong in `.env.example`.**

A process restart is required after changing any variable unless noted otherwise.

| Variable | Required | Default | Example | Security impact | Local-only / Prod-safe | Restart |
|---|---|---|---|---|---|---|
| `TTS_PROVIDER` | No | `voxcpm` | `mock` | None | Both | Yes |
| `TTS_MOCK_MODE` | No | `false` | `true` | None (produces fake audio) | Both (tests/CI) | Yes |
| `VOXCPM_MODEL` | No | local `pretrained_models/VoxCPM2` if present, else `openbmb/VoxCPM2` | `/models/VoxCPM2` | Internal path — not exposed via API (`safe_summary` masks to `local:<name>`) | Both | Yes |
| `VOXCPM_DEVICE` | No | `auto` | `cpu`, `mps`, `cuda`, `cuda:0` | None | Both | Yes |
| `VOXCPM_DTYPE` | No | `auto` | `auto` | None | Both | Yes (reserved: read but not yet applied; the model picks its own dtype) |
| `VOXCPM_OUTPUT_DIR` | No | `data/outputs` | `data/outputs` | Controls where audio is written; keep inside app data dir | Both | Yes |
| `VOXCPM_MAX_TEXT_LENGTH` | No | `2000` | `500` | DoS guard (reject huge inputs) | Both | Yes |
| `VOXCPM_MAX_AUDIO_SECONDS` | No | `60` | `30` | Reference-upload abuse guard | Both | Yes |
| `VOXCPM_MAX_UPLOAD_MB` | No | `25` | `10` | Upload-size DoS guard | Both | Yes |
| `VOXCPM_ALLOWED_AUDIO_EXT` | No | `wav,mp3,flac,m4a,ogg` | `wav,mp3` | Restricts accepted upload types | Both | Yes |
| `VOXCPM_ALLOWED_OUTPUT_FORMATS` | No | `wav` | `wav` | Restricts output formats | Both | Yes |
| `VOXCPM_OUTPUT_RETENTION_HOURS` | No | `72` | `24` | Disk-exhaustion guard | Both | Yes |
| `VOXCPM_MAX_OUTPUT_STORAGE_MB` | No | `2000` | `1000` | Disk-exhaustion guard | Both | Yes |
| `VOXCPM_REQUIRE_AUTH` | No | `auto` | `true` | **High** — `auto` opens access while zero keys exist; `true` always requires a key; `false` disables auth (tests only) | `false` is local/test-only | Yes |
| `VOXCPM_ENABLE_SHARE` | No | `false` | `false` | **High** — `true` opens a PUBLIC Gradio tunnel. Keep `false`. | Local dev only | Yes |
| `VOXCPM_VOICE_CONSENT_ACK` | No | `false` | `true` | Legal — operator attests permission to use reference voices | Both | Yes |
| `PYTORCH_ENABLE_MPS_FALLBACK` | No | (unset) | `1` | None | Apple Silicon | Yes |
| `TOKENIZERS_PARALLELISM` | No | (unset) | `false` | None | Both | Yes |

## Auth posture (`VOXCPM_REQUIRE_AUTH`)
- `auto` (default): endpoints are open **only while no API keys exist** (dev bootstrap). Once any key is created (via the Admin Hub or `POST /api/keys`), auth is enforced on sensitive endpoints.
- `true`: always require a valid key, even with zero keys. Use this for any exposed deployment.
- `false`: never require auth. **Tests only.** Never use on an exposed host.

Gated endpoints (require auth per the posture above): `POST/DELETE /api/profiles`, all `/api/keys*` (incl. `/reveal`), `POST /api/generate`, `POST /api/tts`, `POST /api/generate-script`, `POST /v1/text-to-speech/*`.
Open endpoints: `GET /health`, `GET /ready`, `GET /api/themes`, `GET /api/profiles`, `GET /v1/voices`. `GET /api/profiles/{id}/audio` (a real person's reference voice) requires a key since 2026-12-15.

## Voice-consent policy
When a request supplies reference audio (profile creation with an upload, or cloning),
the service requires consent: either `VOXCPM_VOICE_CONSENT_ACK=true` (operator-level)
or `consent=true` on the request. Otherwise it returns `403 voice_consent_required`.
This is a safeguard against unauthorized voice cloning; it is a policy gate, not a
legal guarantee — the operator remains responsible for lawful use.

## Secrets handling
- API keys live in `data/api_keys.json` (git-ignored). Never commit it.
- `.env` is git-ignored; only `.env.example` (placeholders) is committed.
- The config `safe_summary()` used at startup and in `/ready` never emits keys, tokens, or absolute model paths.
