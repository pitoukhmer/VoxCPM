# VoxCPM Local Benchmark

Controlled, short-text benchmark run on this machine. Short sentences only; no
stress test; no bulk file generation.

**Host:** Apple M3 Max, 14 cores, 36 GB RAM, macOS 27.2.1. No NVIDIA/CUDA.
**Model:** local `pretrained_models/VoxCPM2` (2B), 48 kHz output.
**Command:** `scripts/benchmark.py` / `scripts/smoke_test.py`.

## Mock benchmark (no model)
`TTS_MOCK_MODE=true`

| Metric | Value |
|---|---|
| Provider load | ~0.00 s |
| Generation (per call) | ~0.02 s |
| Audio duration | scales with text (~0.06 s/char) |
| Real-time factor | ~0.006 |
| Purpose | Validates the full API/provider/validation/storage path with zero model cost (used by CI/tests). |

## CPU benchmark (real model)
**Skipped locally — deliberately.** A single real 2B generation peaks at ~9.4 GB RSS
and is substantially slower on CPU than on MPS; running repeated CPU generations on a
97%-full disk / shared workstation was judged an unnecessary resource burn given the
MPS path already validates real inference. The code path is covered by the device
resolver tests and the mock run. To run it later:
`VOXCPM_DEVICE=cpu .venv/bin/python scripts/smoke_test.py`

## CUDA benchmark
**Skipped — no local NVIDIA device.** `torch.cuda.is_available()` is `False` on this
Apple Silicon host. Run later on a CUDA machine:
`VOXCPM_DEVICE=cuda .venv/bin/python scripts/benchmark.py`
(Upstream reports VoxCPM2 needs ~8 GB VRAM; nano-vLLM reaches RTF ~0.13 on an RTX 4090.)

## MPS benchmark (real model — Apple Silicon) ✅ measured

Smoke test (single generation):

| Metric | Value |
|---|---|
| Device | mps |
| Model load | 5.62 s |
| First generation | 43.80 s (4.0 s audio) |
| First-gen RTF (gen/audio) | 10.95 |
| Output | 375 KB, 48 kHz, mono, decodable, duration > 0 |

Benchmark (load + 3 sequential + 2 serialised concurrent):

| Metric | Value |
|---|---|
| Model load | 4.57 s |
| **First generation** | **38.09 s** (includes MPS warmup) |
| **Subsequent (avg)** | **4.84 s** |
| Audio duration (last) | 3.20 s |
| **Steady-state RTF** | **~1.5** (gen ≈ 1.5× audio length) |
| 2 serialised requests (wall) | 8.89 s (≈ 2× single — lock serialises correctly) |
| **Peak RSS** | **~9,437 MB (9.4 GB)** |
| VRAM | N/A (not a CUDA host) |

## Interpretation
- **Warmup matters:** the first generation (~38–44 s) is dominated by MPS warmup; subsequent generations settle to ~5 s for ~3 s of audio (RTF ~1.5). Keep the model warm (load once per process — the provider does this).
- **Memory is the binding constraint:** ~9.4 GB peak per generation. A machine with < ~10–12 GB usable RAM cannot run this model reliably. **This rules out real inference on a Hostinger KVM-2 (typically 8 GB RAM, no GPU)** — see the VPS deployment plan.
- **Concurrency is serialised** by design (`synthesis_lock`) to avoid stacking 9 GB footprints. Throughput scales by adding worker processes/hosts, not by concurrent in-process calls.
