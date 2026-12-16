# GPU worker contract (version 1)

How the Koda Voice server (control plane) talks to a separate GPU worker.

**Status: both sides are written and tested together on one computer. No worker is deployed or connected.**
The worker: `gpu-worker-implementation.md`.
Client code: `src/voxcpm/service/providers/remote_provider.py`. All addresses and keys below are placeholders.

```
Browser ──> Koda Voice server ──HTTPS──> GPU worker
            (users, limits, records)     (model, inference, no customer data kept)
```

The browser never talks to the worker and never learns its address or key.

## Settings on the server

| Variable | Example | Meaning |
|---|---|---|
| `TTS_BACKEND` | `remote` | Use the worker. `TTS_MOCK_MODE=true` overrides this and keeps mock audio |
| `GPU_WORKER_URL` | `https://gpu-worker.example.com` | Empty means no worker: requests get `gpu_worker_not_configured` |
| `GPU_WORKER_API_KEY` | `REPLACE_WITH_WORKER_KEY` | Sent to the worker only |
| `GPU_WORKER_TIMEOUT_SECONDS` | `120` | Longest wait for one job |
| `GPU_WORKER_MAX_CONCURRENCY` | `1` | Jobs the server sends at the same time |
| `GPU_WORKER_MAX_AUDIO_SECONDS` | empty | Longest audio for one job |
| `GPU_WORKER_MAX_TEXT_LENGTH` | empty | Longest text for one job |

The address must be `https://`. Plain `http://` is accepted only for `localhost`.

## Authentication

Every call, including health and readiness, carries:

```
Authorization: Bearer REPLACE_WITH_WORKER_KEY
X-Contract-Version: 1
```

The worker answers `401` to a missing or wrong key. The client treats `401` and `403` as an operator problem: it logs
the fact, and the customer sees "not available", never "your key is wrong". Redirects are not followed, so the key
cannot be sent to another host.

## Endpoints

### 1. Health: `GET /health`

`200 {"status": "ok"}` when the process runs, even while the model is loading. For the worker's own monitoring;
the client does not call it.

### 2. Readiness: `GET /ready`

`200` when the model is loaded, `503` while it is not.

```json
{"ready": true, "contract_version": "1", "model_version": "voxcpm2-2026.1", "max_concurrency": 1}
```

The client refuses a different `contract_version`. It keeps the answer for 60 seconds, because the server's own `/ready`
page is public and must not wake a sleeping GPU on every visit.

### 3. Generate: `POST /v1/jobs`

Header: `Idempotency-Key: <job_id>`. Answer: `202` with the job status object.

```json
{
  "contract_version": "1",
  "job_id": "3f0c6f0e6f0b4c0a9a53b1f2c7d8e9aa-1",
  "text": "សួស្តី",
  "language": "km",
  "voice": {
    "instruction": "A warm woman, calm and clear",
    "seed": 1234,
    "reference_audio": {"encoding": "base64", "sha256": "<hex>", "data": "<base64>"},
    "reference_text": null
  },
  "options": {"cfg_value": 2.0, "inference_timesteps": 8, "denoise": false},
  "output_format": "wav",
  "max_audio_seconds": 60
}
```

| Field | Rules |
|---|---|
| `job_id` | Chosen by the server. A script sends one job per line: `<job>-1`, `<job>-2`, … |
| `text` | Required, UTF-8, already checked for length |
| `language` | ISO code or `null`. Only a hint: the server sends `km` when it sees Khmer letters. The model detects languages itself |
| `voice.instruction` | Description of the voice. May be empty |
| `voice.seed` | Integer or `null`. The same seed should give the same voice |
| `voice.reference_audio` | `null`, or the recording itself, at most 25 MB before encoding. WAV, MP3, FLAC or OGG: detect it from the content |
| `output_format` | Always `wav` in version 1 |
| `max_audio_seconds` | Stop and fail with `audio_too_long` above this. `null` means no limit |

There is no voice-profile id in the request. Voice profiles stay on the server; the worker gets only what one job needs.

**Reference audio.** The server sends a recording only after the user confirmed permission when uploading it. The worker
must check `sha256`, keep the file in memory or a temporary file, delete it when the job ends, and never log it, reuse it
for another job or train on it.

### 4. Status: `GET /v1/jobs/{job_id}`

```json
{
  "job_id": "3f0c6f0e6f0b4c0a9a53b1f2c7d8e9aa-1",
  "status": "completed",
  "model_version": "voxcpm2-2026.1",
  "seed": 1234,
  "audio": {"sha256": "<hex>", "duration_seconds": 3.2, "sample_rate": 48000},
  "error": null
}
```

`status` is `queued`, `running`, `completed`, `failed` or `cancelled`. The client asks once a second.

### 5. Finished audio: `GET /v1/jobs/{job_id}/audio`

`200` with `Content-Type: audio/wav`. The client checks the SHA-256, the size, that it decodes, and its length. Keep the
audio for at least 10 minutes, then delete it.

### 6. Cancel: `DELETE /v1/jobs/{job_id}`

Stops the job and frees the GPU. Answers `200` with the status object, also when the job is already finished or unknown.
The client calls this when the customer cancels, when its own time limit passes, and when it gives up on a job. Because
that call can be lost, **the worker must also stop any job that runs longer than its own limit**.

## Errors

Any `4xx`/`5xx`, and a job with `status: failed`, carries:

```json
{"error": {"code": "audio_too_long", "message": "For the server log only"}}
```

The client never shows or logs `message`, because it may contain paths. It uses the code:

| Worker answer | Customer gets |
|---|---|
| `invalid_request`, `text_too_long`, `audio_too_long`, `invalid_reference_audio`, `unsupported_language` | `400`, same code |
| `401`, `403`, or no connection after the retries | `503 gpu_worker_unavailable` |
| Time limit passed | `504 gpu_worker_timeout` |
| Wrong checksum, broken or empty audio, unexpected answer | `502 gpu_worker_bad_response` |
| Anything else | `502 gpu_worker_failed` |

A failure is always an error. Mock audio or silence is never returned in its place.

## Timeouts, retries and repeats

- One job has `GPU_WORKER_TIMEOUT_SECONDS` in total, from sending it to the end of the download. Before that, it may wait
  equally long for a free place under `GPU_WORKER_MAX_CONCURRENCY`, then it fails with `503 busy`. One HTTP call has at most 30 seconds.
- The worker's cold start counts too. If it needs longer than the limit, raise the limit or keep a worker warm.
- Connection errors and `429`, `502`, `503`, `504` are tried up to 3 times, waiting 1 then 2 seconds. Other answers are not retried.
- A repeated `POST /v1/jobs` with a known `job_id` must return the existing job and must not generate twice. Remember ids for at least one hour.
- A failed job is not sent again automatically. The customer decides.

## Concurrency

The server never has more than `GPU_WORKER_MAX_CONCURRENCY` jobs open. `MAX_CONCURRENT_JOBS` must be raised as well
for studio jobs to run in parallel. A worker at its own limit answers `429`.

## Limits and usage

The server checks text length, expected audio length, jobs per customer and the monthly limit **before** calling the worker.
Expected length is an estimate (about 13 characters per second), so `max_audio_seconds` is the hard stop.

Usage is recorded on the server in `data/usage/<YYYY-MM>.jsonl`, one line per request or job: `user_id`, `job_id`, `status`,
`error_code`, `audio_seconds`, `request_seconds`, `provider`, `model_version`, `created_at`, `completed_at`. No text, voices or keys.

## `model_version`

A string that changes whenever the weights or inference settings change. It is stored with every usage record.

## Before a real worker may be connected

1. Build the worker to this contract and test it with real Khmer and English text on a GPU.
2. Confirm the provider's data handling for customers' voice recordings.
3. Decide `MONTHLY_AUDIO_SECONDS` and `MAX_AUDIO_SECONDS`, and set a spending limit at the provider.
4. Only then set `TTS_BACKEND=remote` and `TTS_MOCK_MODE=false`. The VPS stays the control plane and never loads the model.

Providers with their own job format (for example a serverless queue) need a small adapter in front of the worker.
