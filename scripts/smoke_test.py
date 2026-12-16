"""Local VoxCPM smoke test.

Loads the configured provider, generates one short sentence, saves it to the
controlled output dir, and validates the result. Works in mock mode
(TTS_MOCK_MODE=true) without any model, or with the real model on MPS/CPU/CUDA.

Usage:
  .venv/bin/python scripts/smoke_test.py
  TTS_MOCK_MODE=true .venv/bin/python scripts/smoke_test.py
  VOXCPM_DEVICE=mps .venv/bin/python scripts/smoke_test.py

Prints only safe information (no secrets, no private paths).
"""

import os
import sys
import time
from pathlib import Path

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, _ROOT)  # repo root so the real provider can import app.py
sys.path.insert(0, os.path.join(_ROOT, "src"))

# These scripts check the real voice. The service itself defaults to mock.
if not os.environ.get("TTS_PROVIDER"):
    os.environ.setdefault("TTS_BACKEND", "voxcpm")

from voxcpm.service import get_config, build_provider, SynthesisRequest  # noqa: E402
from voxcpm.service.validation import probe_audio  # noqa: E402

TEXT = "Hello, this is a VoxCPM local smoke test."


def main() -> int:
    cfg = get_config()
    print(f"[smoke] config: {cfg.safe_summary()}")

    out_dir = Path(cfg.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    provider = build_provider(cfg)
    provider.load()
    load_s = time.time() - t0
    print(f"[smoke] provider '{provider.name}' loaded on device '{provider.device}' in {load_s:.2f}s")

    if not provider.is_ready:
        print("[smoke] FAIL: provider not ready", file=sys.stderr)
        return 1

    t1 = time.time()
    res = provider.synthesize(SynthesisRequest(text=TEXT, inference_timesteps=8))
    gen_s = time.time() - t1

    import soundfile as sf

    out_path = out_dir / "smoke_test_output.wav"
    sf.write(str(out_path), res.audio, res.sample_rate)

    if not out_path.exists():
        print("[smoke] FAIL: output file missing", file=sys.stderr)
        return 1

    duration, sr, channels = probe_audio(out_path)
    size_kb = out_path.stat().st_size / 1024.0
    rtf = (gen_s / duration) if duration > 0 else float("inf")

    print("[smoke] ---- results ----")
    print(f"[smoke] device:        {provider.device}")
    print(f"[smoke] model load:    {load_s:.2f}s")
    print(f"[smoke] generation:    {gen_s:.2f}s")
    print(f"[smoke] audio duration:{duration:.2f}s @ {sr} Hz, {channels}ch")
    print(f"[smoke] real-time factor (gen/audio): {rtf:.3f}")
    print(f"[smoke] output size:   {size_kb:.1f} KB -> {out_path.name}")

    ok = out_path.exists() and duration > 0
    print(f"[smoke] {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
