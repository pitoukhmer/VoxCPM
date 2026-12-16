# GPU worker: how it is built and run

Code: `gpu_worker/`. Image: `Dockerfile.gpu-worker`. Compose profile: `gpu-worker`.

**Status: runs on the Hostinger RTX 4090 server, and the KVM 2 uses it through a private tunnel since 2026-12-16.**

The worker follows `gpu-worker-contract.md`, version 1, exactly as the KVM 2 client
(`src/voxcpm/service/providers/remote_provider.py`) already speaks it. The client was not changed.

## Architecture

```
KVM 2: website, users, voices, limits  ──private tunnel──>  GPU server: 127.0.0.1:9100
       RemoteGPUProvider                                     gpu_worker  ──> VoxCPM2 on the GPU
```

| File | Job |
|---|---|
| `config.py` | Reads the settings. Refuses unsafe ones, and then the worker does not start |
| `app.py` | The HTTP routes and the token check |
| `schema.py` | Checks every field of a job and the reference recording |
| `jobs.py` | Queue, time limit, cancelling, output files, cleaning up, stopping |
| `engine.py` | The VoxCPM2 model, or a test tone in mock mode |
| `__main__.py` | `python -m gpu_worker`, and `--check` for the container's health check |

One thread loads the model once at the start and makes all audio, one job at a time. Jobs are kept in memory only.
The worker has no database, users or voice profiles, and does not import the website.

## API

`gpu-worker-contract.md` has the full request and answer formats. What this worker does with them:

| Call | Answer |
|---|---|
| `GET /health` | `200 {"status":"ok"}` while the process runs, also while the model loads |
| `GET /ready` | `200` when the model is loaded. `503` while loading, after a failed load, while stopping, or when a job hangs more than 30 s past its limit |
| `POST /v1/jobs` | `202` and the job. A known `job_id` returns the same job and never makes audio twice |
| `GET /v1/jobs/{job_id}` | `200` and the job: `queued`, `running`, `completed`, `failed` or `cancelled`. `404` if unknown |
| `GET /v1/jobs/{job_id}/audio` | `200 audio/wav`. `404` if there is none |
| `DELETE /v1/jobs/{job_id}` | `200` and the job, also when finished or unknown |

Errors look like `{"error": {"code": "...", "message": "..."}}`:

| Status | Codes |
|---|---|
| 400 | `invalid_request`, `text_too_long`, `invalid_reference_audio`, `unsupported_language` |
| 401 | `unauthorized` |
| 404 | `not_found` |
| 413 | `invalid_request`: the body is too large |
| 429 | `busy`: one job runs and the waiting places are full |
| 503 | `not_ready` |
| In a failed job | `audio_too_long`, `timeout`, `out_of_memory`, `generation_failed` |

Details the contract leaves open:

- Unknown fields are refused. A request that names a voice or profile fails with `invalid_request`; it never gets a different voice.
- Accepted ranges: `cfg_value` 0.1–10, `inference_timesteps` 1–50, `seed` 0 to 2³²−1, instruction up to 2,000 characters.
- `language` is checked against the model's 30 languages and is otherwise only a hint.
- `denoise: true` with a recording is refused unless `WORKER_DENOISER=true`. The website sends `false` unless an API user asks for it.
- Cancelling an unknown job is remembered, so a request that arrives after its own cancellation does not run.

## Settings

Placeholders are in `gpu_worker/.env.example`. Real values go in `gpu_worker/.env` on the GPU server, never in Git.

| Variable | Default | Meaning |
|---|---|---|
| `WORKER_MODE` | `real` | `mock` makes test tones without a model |
| `WORKER_AUTH_TOKEN` | none, required | At least 32 random characters. The same value as `GPU_WORKER_API_KEY` on the KVM 2 |
| `VOXCPM_DEVICE` | `cuda` | Without CUDA the worker stays "not ready". It never switches to the CPU or to mock by itself |
| `VOXCPM_MODEL` | none, required in real mode | Folder with the model files. Nothing is downloaded |
| `WORKER_MODEL_DIR` | `./pretrained_models/VoxCPM2` | Compose only: that folder on the host, mounted read-only |
| `WORKER_BIND_HOST` | `127.0.0.1` | Another address is refused unless `WORKER_ALLOW_NON_LOCAL_BIND=true` |
| `WORKER_BIND_PORT` | `9100` | |
| `WORKER_OUTPUT_DIR` | none, required | Folder for finished audio. Compose uses memory, so nothing reaches the disk |
| `WORKER_MAX_CONCURRENCY` | `1` | Only 1 is accepted |
| `WORKER_MAX_QUEUE` | `1` | Jobs that may wait |
| `WORKER_TIMEOUT_SECONDS` | `120` | Longest time one job may run |
| `WORKER_MAX_TEXT_LENGTH` | `2000` | Keep it at least as high as `MAX_TEXT_LENGTH` on the KVM 2 |
| `WORKER_MAX_AUDIO_SECONDS` | `0` | Longest audio. `0`: only the limit sent with each job |
| `WORKER_DENOISER` | `false` | Noise removal. Needs an extra model that is downloaded on first use. Not available in Compose |

## Authentication

Every route, health included, needs `Authorization: Bearer <token>`. The comparison takes the same time for every wrong
token. The worker does not start with an empty, short or placeholder token. There are no documentation pages.

To change the token: put the new one in both `.env` files and restart both services. Jobs fail in between.

## Life of a job

1. The token, size, fields and recording are checked. A refused job is not stored.
2. The job waits, or starts if the GPU is free.
3. The recording, if any, is written as a clean WAV to a private temporary folder for the model.
4. Between steps, about every 0.16 s of audio, the worker checks for cancelling and the time limit.
5. The audio is written to the output folder under a random name.
6. The text and recording are dropped when the job ends, however it ends.
7. The audio is deleted after 15 minutes. The job is forgotten after one hour.

The maximum length is checked when the audio is complete, so a job that is too long still uses GPU time until then.

## Audio format

**Out:** WAV, mono, 16-bit, 48 kHz, with SHA-256 and length in the job.

**Reference recording in:** WAV, MP3, FLAC or OGG, recognised by content. 1 or 2 channels, 8–192 kHz, up to 25 MB and 60 s.
The checksum must match.

## Model

- VoxCPM2 (`openbmb/VoxCPM2`), about 5 GB in one folder: `config.json`, `model.safetensors`, `audiovae.pth` and the tokenizer files.
- Older VoxCPM models are refused.
- `model_version` is `voxcpm2-` and a fingerprint of the model files, so a changed model is visible in the usage records.
- Prompts are built the same way as in the app, so a voice should sound the same on both.
- With `VOXCPM_DEVICE=cuda` the model is compiled during the start. Expect the first start to take minutes. `cuda:0` works but skips this.

## GPU memory

Measured on the RTX 4090 (24 GB) on 2026-12-16: 5.8 GB at the peak, about 6.7 GB including the driver's own use.

| Job | Audio | Time |
|---|---|---|
| 100 Khmer characters | 7.4 s | 2.3 s |
| 100 Khmer characters, cloned voice | 6.2 s | 2.0 s |
| 1,000 Khmer characters | 71 s | 23 s |
| 2,000 Khmer characters (the limit) | 140 s | 42 s |

The first job after a start takes 5 to 6 s, and the first cloned voice ever took 21 s. A start takes just under 3 minutes.
The same seed gave the same length within one run, but a slightly different length after a restart (7.4 s and 7.8 s).

## Concurrency

One job at a time. The loaded model holds the state of a single generation, so two at once would damage both. More speed
needs a second worker on another GPU, which the current client cannot use yet: it knows one address.

`GPU_WORKER_TIMEOUT_SECONDS` on the KVM 2 includes the waiting time. Keep `GPU_WORKER_MAX_CONCURRENCY=1` there.

## When something fails

| Problem | Worker | Customer sees |
|---|---|---|
| Model or GPU missing | Runs, `/ready` is 503, the log has the reason | "Not available right now" |
| Wrong token | 401 | "Not available right now" |
| Full | 429 | The client tries 3 times, then "not available right now" |
| Bad text or recording | 400 with a reason | The reason |
| Too slow | Job stopped, `timeout` | "Could not be made" or "took too long" |
| GPU memory full | Job fails, memory is freed, the worker goes on | "Could not be made" |
| Worker restarts | All jobs and audio are gone | The job fails and can be sent again |
| Job hangs inside the GPU driver | `/ready` is 503 and the container is "unhealthy". Docker does not restart it by itself: `docker restart voxcpm-gpu-worker` | "Not available right now" |

The log has job ids, states, times and lengths. It does not have tokens, text, recordings or error messages from the model.

**Stopping** (`docker stop`, Ctrl+C): no new jobs, the running job stops at its next step, the files are removed, and the process ends.

## What the GPU server needs

- Linux on x86-64, an NVIDIA driver for CUDA 12.8 or newer, Docker with Compose, and the NVIDIA Container Toolkit.
- About 30 GB of free disk for the image, its build and the model.
- The model folder, readable by every user (`chmod -R a+rX`), because the container runs as a normal user.
- Port 9100 closed in the firewall. Compose publishes it on `127.0.0.1` only.

## Private networking

The worker must never be reachable from the internet. The client also has a rule: it accepts `https://`, or plain `http://`
for `localhost` only. And `localhost` inside the KVM 2 container is the container, not the server around it. Two ways fit both rules:

1. **SSH tunnel in a small container that shares the website container's network (simplest).** Use
   `network_mode: "service:voxcpm-cpu"` and `ssh -N -L 127.0.0.1:9100:127.0.0.1:9100`. Then `GPU_WORKER_URL=http://127.0.0.1:9100`
   works without code changes. Use a new SSH key that can only open this port: `restrict,port-forwarding,permitopen="127.0.0.1:9100"`.
2. **WireGuard with HTTPS.** A reverse proxy with a certificate on the GPU server's private address, and
   `GPU_WORKER_URL=https://<private name>`.

**The first way is in use.** On the KVM 2, `/opt/voxcpm/app/docker-compose.override.yml` (not in Git, example in
`gpu_worker/kvm2-tunnel.override.example.yml`) adds the container `voxcpm-gpu-tunnel` to the `cpu` profile, so it starts
with the website. Its key is in `/opt/voxcpm/gpu-tunnel`. On the GPU server it belongs to the user `koda-tunnel`, who cannot
log in or run commands and can only open `127.0.0.1:9100`.

The tunnel reconnects by itself: at once when the connection drops, and in about 45 s when only the website container is
restarted. If the GPU server gets a new address, port or identity, change the override file and `known_hosts`.

## Deploying, for later

Not run. On the GPU server, in a checkout of `voxcpm-staging`:

```bash
cp gpu_worker/.env.example gpu_worker/.env && chmod 600 gpu_worker/.env
```

Fill in `WORKER_AUTH_TOKEN` (for example from `openssl rand -hex 32`) and `WORKER_MODEL_DIR`. Then:

```bash
docker compose --env-file gpu_worker/.env --profile gpu-worker up -d --build
```

```bash
docker exec voxcpm-gpu-worker python -m gpu_worker --check && echo READY
```

Run the CUDA tests there before connecting the KVM 2. They need a Python environment with the project's `dev` extras:

```bash
VOXCPM_MODEL=/path/to/VoxCPM2 python -m pytest -rs tests/test_gpu_worker_model.py
```

### Without Docker (how the RTX 4090 runs today)

Hostinger's GPU instance is itself a container without Docker, so the worker is a systemd service: `gpu_worker/koda-worker.service`.

| What | Where on the GPU server |
|---|---|
| Code from commit `5b7d25e`, and its Python | `/opt/koda-worker/app` |
| Model | `/opt/koda-worker/model` |
| Settings and token, readable by root only | `/etc/koda-worker.env` |
| Audio, in memory, removed on stop | `/run/koda-worker` |

`sudo systemctl status|restart|stop koda-worker` controls it and `sudo journalctl -u koda-worker` shows the log. It starts by
itself after a crash and is set to start after a reboot. To remove it: stop and disable the service, then delete the places above.

## Rollback

1. On the KVM 2, set `TTS_MOCK_MODE=true` in `/opt/voxcpm/.env.staging` and run the line below in `/opt/voxcpm/app`. The
   website makes test tones again. The settings from before the connection are in `/opt/voxcpm/backups`, named `before-gpu`.
   `docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu up -d --no-build`
2. Stop the worker: `docker compose --env-file gpu_worker/.env --profile gpu-worker down`
3. For an older worker: before each update run `docker tag voxcpm-gpu-worker voxcpm-gpu-worker:previous`. To go back, tag it
   the other way round and start with `up -d --no-build`.

The worker keeps no data, so there is nothing to restore.

## What was tested

On an Apple M3 Max Mac, 2026-12-16:

- Settings, token, bad input, recordings, job life, cancelling, time limit, cleaning up, stopping and log privacy, with a pretend model.
- The unchanged KVM 2 client against the running worker over a local port.
- The real VoxCPM2 model through the worker on the Mac's own GPU (MPS): Khmer speech, both kinds of voice cloning, the same
  audio from the same seed, and cancelling in the middle of a job.
- A local copy of the website making Khmer speech through the worker, and its message when the worker is gone.
- The full `linux/amd64` image on a computer without an NVIDIA GPU: it builds, has PyTorch for CUDA 12.8, runs as a normal
  user with a read-only disk, publishes `127.0.0.1` only, becomes healthy in mock mode and stops cleanly. In real mode it
  stays "not ready", as it should.

On the RTX 4090 server, the same day: both CUDA tests and the other worker tests passed. The KVM 2 client code, run on that
server, made Khmer, English and cloned speech and cancelled a job. Stop, start and crash recovery worked.

On https://tts.learnwithkoda.tech after connecting: demo, studio, API with 1,000 and 1,990 Khmer characters (31 s and 52 s),
a cloned voice, and recovery from a stopped tunnel, a dropped connection and a restarted website container.

**Not tested:** a reboot of either server.
