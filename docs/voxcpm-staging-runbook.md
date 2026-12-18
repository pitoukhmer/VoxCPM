# VoxCPM Staging Runbook — Hostinger KVM 2

**For:** Pitou · **Prepared:** 2026-12-15 · **Deploys:** branch `voxcpm-staging`, verified application code commit `4db5e45`
**Mode:** staging only, **mock TTS** (no real model), **auth required**, private (localhost-only).

This is the hands-on companion to `voxcpm-vps-deployment-plan.md`. Copy the commands one block
at a time and check each **✅ Expect** line before moving on. If anything differs, **stop** and
don't improvise: nothing in this runbook touches your other apps, so stopping is always safe.

**What this deploys:** the VoxCPM web UI and API in a Docker container named `voxcpm-cpu`, under
its own Compose project `voxcpm`, listening on `127.0.0.1:8200`. Mock mode
returns placeholder audio, so you can test accounts, keys, the UI and the API without loading the
9.4 GB model, which the KVM 2 cannot run.

**What it never touches:** `2sisters`, `koda`, `VibeVoice`, `n8n`, `pitoufoods-app`, Dockpanel,
Traefik, ports 80/443, the firewall, DNS, or any other Docker volume.

Commands assume you are `root`. If not, prefix them with `sudo`.

### Where things live on the VPS

| What | Path |
|---|---|
| Code (git checkout of `voxcpm-staging`) | `/opt/voxcpm/app` |
| Settings (no secrets, `chmod 600`) | `/opt/voxcpm/.env.staging`, **outside** the checkout |
| Memory/CPU cap (untracked) | `/opt/voxcpm/app/docker-compose.override.yml` |
| Data (API keys, profiles, outputs) | Docker volume `voxcpm_voxcpm-data` |

Every Compose command must be run from `/opt/voxcpm/app` and include
`-p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu`. Without `--env-file`, Compose finds
no settings, falls back to port 8000 (already used by VibeVoice) and leaves mock mode off.

> **Status, 2026-12-18:** steps 0–7 are done on srv849735. The container runs commit `4db5e45`,
> healthy and capped at 1.5 GiB. The checkout there is on branch `koda-voice-website-port`, which
> points to the same commit as `voxcpm-staging`. Mock mode is now **off** (`TTS_MOCK_MODE=false`):
> real voices come from the GPU worker over the private tunnel in `docker-compose.override.yml`
> (see `gpu-worker-implementation.md`). The mock-mode steps below describe the original install.
> For day-to-day work, jump to **Everyday commands**. Steps 1–5 are for a fresh install only.

---

## Step 0 — Before you connect (in Hostinger hPanel)

1. **Take a VPS snapshot** (hPanel → VPS → Snapshots & Backups → Create snapshot). This is your
   full-machine undo button.
2. Have ready: your VPS IP and SSH login. You will create the staging API key on the VPS in step 6.

## Step 1 — Connect and run read-only checks

```bash
ssh root@<YOUR_VPS_IP>
```

```bash
free -h
df -h /
docker version --format '{{.Server.Version}}'
docker compose version
docker buildx version
ss -tlnp | grep -E ':8200\b' || echo "port 8200 is free"
docker ps -a --format '{{.Names}}' | grep -x voxcpm-cpu || echo "no voxcpm-cpu container yet"
docker volume ls --format '{{.Name}}' | grep voxcpm || echo "no voxcpm volumes yet"
ls -d /opt/voxcpm/app 2>/dev/null || echo "/opt/voxcpm/app does not exist yet"
```

✅ **Expect, and stop if any line differs:**
| Check | Needed |
|---|---|
| `free -h` → *available* column | **≥ 2.5 Gi** (the build needs ~1–2 GB; the running container ~0.7 GB) |
| `df -h /` → *Avail* | **≥ 15 G** (image ~5 GB plus build cache) |
| `docker compose version` | **v2.24 or newer** (the compose file uses `env_file: required: false`) |
| `docker buildx version` | prints a version (the Dockerfile needs BuildKit) |
| port 8200 | `port 8200 is free` |
| container / volumes / folder | all three say "no … yet" / "does not exist yet" |

> If memory is too low, don't start shutting down other apps to make room. Tell me what
> `free -h` shows and we'll decide together (for example, building the image on the Mac instead; see the appendix).

## Step 2 — Get the code (staging branch only)

```bash
mkdir -p /opt/voxcpm
git clone --branch voxcpm-staging --single-branch https://github.com/pitoukhmer/VoxCPM.git /opt/voxcpm/app
cd /opt/voxcpm/app
git merge-base --is-ancestor 4db5e45 HEAD && echo "verified app commit 4db5e45 is included"
git diff --name-only 4db5e45 HEAD -- . ':!docs'
```

✅ **Expect:** `verified app commit 4db5e45 is included`, and the second command prints **nothing**,
meaning only documentation changed after the verified code. If it lists any other file, stop: the
branch has code that wasn't verified.

## Step 3 — Write the staging settings

The settings file holds settings only, no secrets. It lives outside the checkout, so a
`git reset` or re-clone can never overwrite it. Write it fresh rather than copying
`.env.example`, which has inline comments.

```bash
cat > /opt/voxcpm/.env.staging <<'EOF'
TTS_PROVIDER=mock
TTS_MOCK_MODE=true
VOXCPM_DEVICE=cpu
VOXCPM_REQUIRE_AUTH=true
VOXCPM_ENABLE_SHARE=false
VOXCPM_HOST=127.0.0.1
VOXCPM_PORT=8200
EOF
chmod 600 /opt/voxcpm/.env.staging
```

Cap the container so it can never starve your other apps (measured use is ~670 MB):

```bash
cd /opt/voxcpm/app
cat > docker-compose.override.yml <<'EOF'
services:
  voxcpm-cpu:
    mem_limit: 1536m
    memswap_limit: 1536m
    cpus: 1.5
EOF
mkdir -p pretrained_models
```

Check the result before building:

```bash
docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu config | grep -E 'host_ip|published|TTS_MOCK_MODE|REQUIRE_AUTH|ENABLE_SHARE|mem_limit|name: voxcpm'
```

✅ **Expect** (order may vary): `host_ip: 127.0.0.1`, `published: "8200"`, `TTS_MOCK_MODE: "true"`,
`VOXCPM_REQUIRE_AUTH: "true"`, `VOXCPM_ENABLE_SHARE: "false"`, `mem_limit: "1610612736"`, `name: voxcpm`.

## Step 4 — Build the image (10–25 min on 2 vCPU)

```bash
cd /opt/voxcpm/app
docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu build
docker image ls voxcpm-cpu
```

✅ **Expect:** the build ends with `Image voxcpm-cpu Built`, and the image is listed.
While it builds, you can watch memory from a second SSH window with `free -h`. If *available* drops
below ~500 Mi, press `Ctrl+C`; the build stops with nothing else affected.

## Step 5 — Start the container

```bash
cd /opt/voxcpm/app
docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu up -d --no-build
sleep 40
docker inspect -f '{{.State.Health.Status}}' voxcpm-cpu
docker stats --no-stream voxcpm-cpu
curl -fsS http://127.0.0.1:8200/health; echo
curl -fsS http://127.0.0.1:8200/ready; echo
```

✅ **Expect:**
- Health status: `healthy` (if it says `starting`, wait 20 s and re-run that one line)
- Memory: about 0.6–0.8 GiB, with the limit shown as `1.5GiB`
- `/health` → `{"status":"ok","model_loaded":false}`
- `/ready` → `{"ready":true,"provider":"mock","device":"cpu","model":"mock","version":"1.1.0"}`

Re-check the host is still comfortable: `free -h` (available should still be ≥ 1.5 Gi).

## Step 6 — Create your staging API key

```bash
docker exec voxcpm-cpu /app/.venv/bin/python -c "from voxcpm.api_keys import get_api_key_store as g; k=g().create(name='staging-pitou'); print('KEY ID:', k.id); print('SECRET:', k.key)"
```

Copy the **SECRET** straight into your password manager. It is shown **only once**.
Don't paste it into chat, email, or any document. It is stored on the VPS only, in the
`voxcpm_voxcpm-data` volume.

## Step 7 — Smoke test (on the VPS)

Load the key into a variable without it echoing on screen or landing in shell history:

```bash
read -rs KEY   # paste the SECRET, press Enter (nothing is shown)
B=http://127.0.0.1:8200
c(){ curl -s -o /dev/null -w '%{http_code}\n' "$@"; }
```

Run each line and compare:

```bash
c -X POST $B/api/generate -H 'Content-Type: application/json' -d '{"text":"hi"}'                         # ✅ 401 (no key)
c -X POST $B/api/generate -H 'X-API-Key: vox_live_wrong' -H 'Content-Type: application/json' -d '{"text":"hi"}'  # ✅ 401 (bad key)
c $B/api/keys                                                                                              # ✅ 401
c -X POST $B/api/tts -H "X-API-Key: $KEY" -H 'Content-Type: application/json' -d '{"text":"Staging test on the VPS."}'   # ✅ 200
c -X POST $B/api/tts -H "X-API-Key: $KEY" -H 'Content-Type: application/json' -d '{"text":"សួស្តីកម្ពុជា"}'                 # ✅ 200 (Khmer)
c -X POST $B/api/generate -H "X-API-Key: $KEY" -H 'Content-Type: application/json' -d '{"text":"   "}'    # ✅ 400 (empty text)
c -H "X-API-Key: $KEY" $B/api/download/..%2f..%2fetc%2fpasswd                                              # ✅ 404 (traversal blocked)
```

Download one file and check it is real audio:

```bash
curl -s -X POST $B/api/tts -H "X-API-Key: $KEY" -H 'Content-Type: application/json' -d '{"text":"Hello from staging."}' -o /tmp/voxcpm-staging-test.wav
file /tmp/voxcpm-staging-test.wav && rm /tmp/voxcpm-staging-test.wav
unset KEY
```

✅ **Expect:** `RIFF (little-endian) data, WAVE audio, … mono 24000 Hz`

Check the logs contain no errors and no key:

```bash
docker logs --tail 50 voxcpm-cpu
docker logs voxcpm-cpu 2>&1 | grep -c 'vox_live_' # ✅ 0
```

`WARNING … validation_error` lines are expected: they come from the deliberate bad requests above.

## Step 8 — Look at the UI privately (from your Mac)

The service is bound to the VPS's localhost, so reach it through an SSH tunnel. Nothing is opened
to the internet. On your **Mac**:

```bash
ssh -i ~/.ssh/<YOUR_HOSTINGER_KEY> -N -L 8200:127.0.0.1:8200 root@<YOUR_VPS_IP>
```

Leave that running, then open http://localhost:8200 (UI) and http://localhost:8200/docs (API) in
your browser. Press `Ctrl+C` in that terminal to close the tunnel.

**Staging is done when steps 5–8 all pass.** Send me the results (not the key) and we'll plan the
next phase: a domain with HTTPS through your existing reverse proxy, and the GPU worker for real voices.

---

## Everyday commands (run in `/opt/voxcpm/app`)

| Task | Command |
|---|---|
| Status | `docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu ps` |
| Logs (live) | `docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu logs -f --tail 100` |
| Restart | `docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu restart` |
| Stop (keeps data) | `docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu down` |
| Start again | `docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu up -d --no-build` |

Always include `-p voxcpm` (so commands only ever affect this project) and
`--env-file /opt/voxcpm/.env.staging` (so the port, mock mode and auth settings apply).

> Since the GPU-worker preparation, the memory and CPU limits from step 3 are also in `docker-compose.yml`, and the
> `cpu` profile is mock unless `TTS_MOCK_MODE=false` is set. Keep the settings file from step 3 as it is.

## Updating to a newer staging commit

```bash
cd /opt/voxcpm/app
git fetch origin voxcpm-staging
git log --oneline HEAD..origin/voxcpm-staging   # review what's new
git reset --hard origin/voxcpm-staging            # .env.staging (outside the checkout) and the untracked override are kept
docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu build
docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu up -d --no-build
```

Then repeat steps 5 and 7.

## Rollback / remove staging

Only VoxCPM's own resources are touched:

```bash
cd /opt/voxcpm/app
docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu down       # stops and removes the container; keeps the data volume
docker image rm voxcpm-cpu                        # frees ~5 GB
```

That fully undoes the deployment. Two extra steps are **permanent**, so run them only if you're sure:
- `docker volume rm voxcpm_voxcpm-data` deletes the staging API keys and any test profiles.
- `rm -rf /opt/voxcpm` deletes the code folder and the settings file `.env.staging`.

**Never** run `docker system prune`, `docker volume prune`, or `docker compose down -v` on this
VPS: those can delete data belonging to your other apps.

**Emergency stop** (e.g. memory trouble): `docker stop voxcpm-cpu`

---

## Appendix — Build on the Mac instead (if the VPS is short on memory)

The Mac can build the `linux/amd64` image and copy it over (~1.4 GB upload). On the **Mac**, from a
clean checkout of `voxcpm-staging`:

```bash
cd ~/VoxCPM
git switch voxcpm-staging
git status --short   # should show nothing tracked as modified
docker compose --profile cpu build
docker save voxcpm-cpu:latest | gzip | ssh root@<YOUR_VPS_IP> 'gunzip | docker load'
```

Then on the VPS, do steps 2–3 (you need the compose files and `.env.staging`), skip step 4, and continue at step 5.

## Not in this phase
- Real VoxCPM voices: the KVM 2 has no GPU and too little RAM. The next phase adds a GPU worker.
- A public domain or HTTPS: comes after staging passes, through your existing reverse proxy.
  Don't change Traefik or Dockpanel for this.
- The Admin Hub (`admin_server.py`, port 8809): not part of the container; keep it off the VPS
  for now (it has no login).
