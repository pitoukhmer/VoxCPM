"""Small, controlled local benchmark (short text only).

Measures model load time, first vs subsequent generation time, audio duration,
real-time factor, and a tiny controlled concurrency check. Deliberately bounded
(few short generations) to avoid a stress test or filling disk.

Usage:
  TTS_MOCK_MODE=true .venv/bin/python scripts/benchmark.py        # mock
  VOXCPM_DEVICE=mps  .venv/bin/python scripts/benchmark.py        # real MPS
"""

import os
import sys
import time
import threading

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, _ROOT)  # repo root so the real provider can import app.py
sys.path.insert(0, os.path.join(_ROOT, "src"))

# These scripts check the real voice. The service itself defaults to mock.
if not os.environ.get("TTS_PROVIDER"):
    os.environ.setdefault("TTS_BACKEND", "voxcpm")

from voxcpm.service import get_config, build_provider, SynthesisRequest  # noqa: E402
from voxcpm.service.providers import synthesis_lock  # noqa: E402

SHORT = "This is a short benchmark sentence."
N_SEQUENTIAL = 3
N_CONCURRENT = 2


def _rss_mb():
    try:
        import resource

        maxrss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # macOS reports bytes, Linux reports kilobytes.
        return maxrss / (1024 * 1024) if sys.platform == "darwin" else maxrss / 1024
    except Exception:
        return None


def main() -> int:
    cfg = get_config()
    print(f"[bench] config: {cfg.safe_summary()}")

    t0 = time.time()
    provider = build_provider(cfg)
    provider.load()
    load_s = time.time() - t0
    print(f"[bench] load: {load_s:.2f}s on device '{provider.device}'")

    times = []
    last_dur = 0.0
    for i in range(N_SEQUENTIAL):
        t = time.time()
        res = provider.synthesize(SynthesisRequest(text=SHORT, inference_timesteps=8))
        dt = time.time() - t
        times.append(dt)
        last_dur = res.duration_s or (len(res.audio) / res.sample_rate)
        print(
            f"[bench] gen {i+1}: {dt:.2f}s  audio={last_dur:.2f}s  rtf={dt/last_dur:.3f}"
            if last_dur
            else f"[bench] gen {i+1}: {dt:.2f}s"
        )

    first = times[0]
    subseq = sum(times[1:]) / max(1, len(times) - 1)

    # Controlled concurrency: provider access is serialised by synthesis_lock.
    results = []

    def worker():
        t = time.time()
        with synthesis_lock:
            provider.synthesize(SynthesisRequest(text=SHORT, inference_timesteps=8))
        results.append(time.time() - t)

    threads = [threading.Thread(target=worker) for _ in range(N_CONCURRENT)]
    tc = time.time()
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    conc_wall = time.time() - tc

    print("[bench] ---- summary ----")
    print(f"[bench] model load:            {load_s:.2f}s")
    print(f"[bench] first generation:      {first:.2f}s")
    print(f"[bench] subsequent (avg):      {subseq:.2f}s")
    print(f"[bench] audio duration:        {last_dur:.2f}s")
    if last_dur:
        print(f"[bench] real-time factor:      {subseq/last_dur:.3f}")
    print(f"[bench] {N_CONCURRENT} serialised reqs wall: {conc_wall:.2f}s")
    rss = _rss_mb()
    if rss:
        print(f"[bench] peak RSS:              {rss:.0f} MB")
    print("[bench] (VRAM measured only on CUDA hosts; not available here)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
