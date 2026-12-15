# VoxCPM Local Limitations

What could **not** be verified locally, and why. Local-only phase; nothing remote
was touched.

## Hardware / platform limitations
- **No NVIDIA GPU / CUDA on this host** (Apple M3 Max, MPS/Metal only). `torch.cuda.is_available()` is `False`.
  - **CUDA mode was NOT tested.** The device resolver's CUDA path is covered by a unit test that asserts it *fails clearly* when CUDA is unavailable (`test_device_resolution_cuda_errors_without_gpu`), but real CUDA inference was never executed.
  - Later GPU verification command: `VOXCPM_DEVICE=cuda .venv/bin/python scripts/smoke_test.py` (on a CUDA host with ~8 GB VRAM).
- **Real CPU inference was intentionally not benchmarked.** A single real 2B generation peaks at ~9.4 GB RSS and is much slower on CPU than MPS; running it repeatedly on a 97%-full disk / shared workstation was judged an unnecessary resource burn. The CPU *selection* path is unit-tested (`test_device_resolution_cpu`) and the mock provider runs on CPU. To run later: `VOXCPM_DEVICE=cpu .venv/bin/python scripts/smoke_test.py`.

## Resource limitations
- **Disk ~97% full (~28 GB free).** The VoxCPM2 weights (4.3 GB) are already present, so no download was needed. **Docker images were NOT built locally** (the CUDA base image is multi-GB); Docker was validated only via `docker compose config` and `docker build --check -f Dockerfile.cpu .` (dry-run lint).
- **Peak ~9.4 GB RAM per real generation** (measured on MPS). Hosts with < ~12 GB usable RAM cannot run the real model — this is the basis for the VPS guidance (a KVM-2 with 8 GB cannot run real inference; see `voxcpm-vps-deployment-plan.md`).

## Functional scope not exercised
- **Only MPS real inference** was validated (one short generation). First generation is ~40 s (MPS warmup); steady-state is ~5 s (see `voxcpm-benchmark.md`).
- **No async/job-queue path** exists yet; generation is synchronous with a single-flight `synthesis_lock`. The production queue design is documented, not implemented.
- **Full server (`server.py`) was not started end-to-end in this pass** (it loads the heavy model + Gradio). The API app imports and route presence were verified, and endpoints were exercised via `TestClient` in mock mode. Real `server.py` startup is a documented next step (`.venv/bin/python server.py --port 8000`).

## Pre-existing items left untouched (not introduced by the provider refactor)
- `git diff --check` reports **trailing whitespace** in:
  - `api.py` lines 237–252 — inside `_resolve_profile`, which is **pre-existing user code** (present at session start), not part of the provider integration. Left as-is to avoid overwriting unrelated user changes.
  - `data/admin_logs/server.log` — **user training-run logs** (uncommitted before this session). Left as-is.
- Other pre-existing uncommitted user changes left untouched: `admin_server.py`, `src/voxcpm/core.py`, `src/voxcpm/model/voxcpm2.py`, `src/voxcpm/utils/text_normalize.py`, `templates/admin_dashboard.html`, `tests/test_khmer_support.py`, untracked `src/voxcpm/api_keys.py`.

## Not done (by design / boundary)
- No VPS, SSH, Hostinger, DNS, firewall, remote repo, or production DB access — this phase is local only.
- No commit or push — all work remains uncommitted on branch `voxcpm-integration-local`.
- No `type checker` run — the project has no mypy/pyright config; type checking is not part of its toolchain (only black + flake8 are declared).
