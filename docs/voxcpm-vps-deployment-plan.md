# VoxCPM VPS Deployment Plan (Hostinger KVM 2) — PLAN ONLY

> **This document is a plan. Do NOT execute any of it in the local phase.**
> No SSH, no uploads, no DNS, no firewall changes, no remote commands have been run.
> Secrets are injected later via a secure mechanism; no real credentials appear here.

## 0. Assumptions & the central constraint

- Target: **Hostinger KVM 2** (typically ~2 vCPU, **8 GB RAM**, ~100 GB NVMe, **no GPU**), Ubuntu 24.04, Docker Manager available.
- Existing applications on the VPS must not be disrupted.
- **Hard constraint (measured):** real VoxCPM2 inference peaks at **~9.4 GB RAM** per generation (see `voxcpm-benchmark.md`). **A KVM-2 cannot run the real 2B PyTorch model** — it would OOM. Therefore:

### Inference architecture options (choose one before deploying)
| Option | Where inference runs | KVM-2 role | Notes |
|---|---|---|---|
| **A. API-only on KVM-2 + remote GPU** (recommended) | Separate GPU host/instance running the model, exposed over a private API | Runs web/API/UI, auth, storage, queue; forwards synth to the GPU host | KVM-2 stays light; scales; keeps GPU costs isolated |
| **B. KVM-2 in mock mode** | None (mock audio) | Full stack but `TTS_MOCK_MODE=true` | For demos/integration only — not real speech |
| **C. GGUF / llama.cpp-omni on KVM-2 CPU** | KVM-2 CPU via quantized GGUF (`llama.cpp-omni`) | Everything | Much lower RAM than PyTorch 2B; slower; separate engine, not this PyTorch server. See repo README "On-Device Inference". |
| **D. Bigger instance** | KVM-2 upgraded / GPU VPS | Everything | Only if a single-box PyTorch deployment is required (needs ≥ ~12 GB RAM; GPU for speed). |

The CPU Docker profile here supports **Option A (as the API tier)** and **Option B (mock)** directly.

## 0b. Facts about the actual VPS (from Hostinger's inspection, 2026-12-09)
These override the generic defaults below.
- **Other projects are already running:** `2sisters`, `koda`, `VibeVoice`, `n8n`, `pitoufoods-app`,
  Dockpanel. Deploy VoxCPM as its **own Compose project** (`docker compose -p voxcpm ...`) in its own
  directory (`/opt/voxcpm`). Never run `down`, `prune`, or `restart` against any other project.
- **Port 8000 is already taken on the VPS** (along with 5173, 5678, 8100, 3101). Set
  `VOXCPM_PORT=8200` in `/opt/voxcpm/.env`; compose then binds `127.0.0.1:8200`. Use `8200`
  wherever this plan says `8000` for host-side `curl` checks (the container still listens on 8000 internally).
- **Do not bind 80/443.** The existing reverse proxy owns them; add a route to `127.0.0.1:8200` only
  after staging works.
- **Leave the unhealthy Dockpanel container and the restarting Traefik container alone.** They
  are unrelated; do not repair, replace, or restart them as part of this deployment.
- **Memory pressure:** only ~3.7 GB was free and swap was nearly full. Run **mock mode or
  API-only (Option A)** on the KVM 2. Never load the real model there. Check `free -h` before and
  after `up -d`. If the host gets tight, cap the container with a `mem_limit` in a compose override,
  sized from the measured mock-mode usage (`docker stats voxcpm-cpu`).

## 1. Pre-deployment backup
- Snapshot the VPS (Hostinger panel) before any change.
- Back up existing app data and any existing `docker compose` projects.
- Record currently used ports (`ss -tlnp`) to avoid collisions with 8000.

## 2. VPS resource check
- `nproc`, `free -h`, `df -h`, `docker version`, `docker compose version`.
- Confirm ≥ a few GB free disk for the image + data volume; confirm RAM headroom vs. the chosen inference option.
- Confirm no other service already binds the intended port.

## 3. Required software
- Docker Engine + Compose plugin (Hostinger Docker Manager provides these).
- `curl` (healthchecks). No NVIDIA toolkit for the CPU/API profile.

## 4. Repository checkout
- Clone the repo (or the `voxcpm-integration-local` branch once merged) to `/opt/voxcpm` (or a Hostinger-managed project dir).
- Do **not** ship `.env`, `data/api_keys.json`, or weights via git (all git-ignored).

## 5. Environment setup
- Copy `.env.example` → `.env` on the VPS; set production values:
  - `VOXCPM_REQUIRE_AUTH=true` (mandatory for public)
  - `VOXCPM_ENABLE_SHARE=false`
  - `TTS_MOCK_MODE` / `VOXCPM_DEVICE` per chosen inference option
  - tighten `VOXCPM_MAX_TEXT_LENGTH`, upload limits, retention/size caps for the box.

## 6. Secret injection
- Inject secrets via Hostinger's secure env mechanism or a root-only `.env` (`chmod 600`), never via git or image layers.
- Generate the first API key through the Admin Hub (bound to localhost) or `POST /api/keys` while `require_auth=auto`, then switch to `true`.

## 7. Database migration
- **None required** — storage is JSON/file-based (profiles, projects, keys). If a future job table is added, follow the existing JSON-store pattern; no DB engine needed.

## 8. Persistent volume setup
- Named volume `voxcpm-data` → `/app/data` (profiles, outputs, keys, logs).
- Model weights: mount a host directory (`/opt/voxcpm/pretrained_models`) read-only, or (Option A) keep weights only on the GPU host.
- Ensure volume ownership matches the non-root container user (uid 10001).

## 9. Docker Compose startup
- CPU/API tier: `docker compose --profile cpu up -d --build`
- Mock demo: `TTS_MOCK_MODE=true docker compose --profile cpu up -d --build`
- Do **not** use the `gpu` profile on a non-GPU KVM-2.

## 10. Health-check validation
- `curl -fsS http://127.0.0.1:8000/health` → `{"status":"ok"}`
- `curl -fsS http://127.0.0.1:8000/ready` → `ready:true` (or `503` with mock disabled until the model/GPU backend is up)
- `docker compose ps` shows `healthy`.

## 11. TTS smoke test
- With auth: `curl -X POST http://127.0.0.1:8000/api/generate -H "X-API-Key: <key>" -H "Content-Type: application/json" -d '{"text":"Deployment smoke test."}'`
- Confirm a file id is returned and downloadable via `/api/download/{file}`.
- Run `scripts/smoke_test.py` inside the container for a controlled check.

## 12. Log inspection
- `docker compose logs -f voxcpm-cpu`; confirm structured lines, **no secrets**, request-ids present, no stack traces leaking to clients.

## 13. Rollback procedure
- `docker compose --profile cpu down` (keeps the data volume) and redeploy the previous image/commit.
- Restore the pre-deployment VPS snapshot if needed.
- **Never** `docker compose down -v` unless intentionally discarding `voxcpm-data` (destructive).

## 14. Port & firewall considerations
- Container binds `127.0.0.1:8000`. Expose publicly **only** through a reverse proxy.
- Open only the proxy's 80/443 in the firewall; keep 8000 and the Admin Hub (8809) bound to localhost / private network.
- Do not disrupt existing apps' ports.

## 15. HTTPS & domain requirements
- Terminate TLS at a reverse proxy (Nginx/Caddy/Traefik) with a real certificate (Let's Encrypt).
- Configure DNS separately; set appropriate upload-size limits and timeouts at the proxy (generation can take tens of seconds — raise proxy read timeout).

## 16. GPU architecture options
- See options A–D above. For Option A, run the model on a GPU host (CUDA ≥ 12, ~8 GB VRAM) using the existing `Dockerfile`/`gpu` profile or nano-vLLM/vLLM-Omni, and point the KVM-2 API tier at it over a private network with its own auth.

## 17. Model storage strategy
- Keep the 4.3 GB weights on a mounted host dir or object storage, never baked into the image.
- On Option A, weights live only on the GPU host.

## 18. Backup strategy
- Regular VPS snapshots + periodic backup of the `voxcpm-data` volume (profiles, keys).
- Treat `data/api_keys.json` as a secret in backups (encrypt at rest).

## 19. Monitoring
- Container healthchecks (already defined) + an external uptime check on `/health`.
- Alert on `/ready` flipping to 503, OOM kills, and disk > 85%.
- Ship structured logs to the host journal or a log collector.

## 20. Update procedure
- Pull new code → `docker compose --profile cpu build` → `up -d` (rolling). Keep the previous image tagged for instant rollback.
- Re-run the health + smoke checks (steps 10–11) after each update.

## 21. Emergency shutdown procedure
- `docker compose --profile cpu stop` (fast, preserves data) or `down` (removes containers, keeps volume).
- If compromised: rotate/disable API keys (`POST /api/keys/{id}/toggle`), stop the container, revoke the public proxy route.

---

### Pre-launch gate (must all be true before calling it production)
- [ ] `VOXCPM_REQUIRE_AUTH=true` and at least one key created
- [ ] `VOXCPM_ENABLE_SHARE=false`
- [ ] Real inference backend chosen and `/ready` returns true
- [ ] TLS reverse proxy in front; 8000/8809 not publicly exposed
- [ ] Backups + monitoring in place
- [ ] Logs confirmed secret-free
