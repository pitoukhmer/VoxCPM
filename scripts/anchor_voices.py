"""Lock the ready-made voices: make takes, listen, and keep one per voice.

Run on the host that serves the website, with the same settings, so takes come from the
same model and land in the same data folder (data/anchors, or VOXCPM_ANCHORS_DIR):

    python scripts/anchor_voices.py takes --voice deep-man --count 3    # make 3 takes to listen to
    python scripts/anchor_voices.py takes --all --count 2 --language km
    python scripts/anchor_voices.py list                                 # kept takes and waiting takes
    python scripts/anchor_voices.py keep deep-man 11031                  # keep the take made with seed 11031
    python scripts/anchor_voices.py remove deep-man                      # back to the description

Making takes uses the GPU like any other request. Test mode (mock) is refused: a test tone
must never become a voice. Nothing changes for customers until a take is kept, and a kept
take is used from the next request on.
"""

from __future__ import annotations

import argparse
import random
import sys
import tempfile
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from voxcpm.anchors import ANCHOR_LANGUAGES, anchor_text, get_anchor_store
from voxcpm.voice_catalog import PRESET_VOICES, get_preset

QUALITY_STEPS = 18  # the studio's "best"


def _provider():
    from voxcpm.service import get_config, get_provider

    if get_config().effective_provider() == "mock":
        raise SystemExit("Test mode is on (TTS_MOCK_MODE or TTS_BACKEND=mock). Takes need the real voice model.")
    return get_provider()


def make_takes(voice_ids, count: int, language: str, provider=None) -> list:
    from voxcpm.audio_assembler import save_wav
    from voxcpm.service import SynthesisRequest

    provider = provider or _provider()
    store = get_anchor_store()
    text = anchor_text(language)
    made = []
    for voice_id in voice_ids:
        preset = get_preset(voice_id)
        # The first take uses the voice's own seed, so it is close to how it sounds today.
        seeds = [preset["seed"]] + [random.randint(1, 2**31 - 1) for _ in range(max(0, count - 1))]
        for seed in seeds:
            result = provider.synthesize(SynthesisRequest(
                text=text, control_instruction=preset["instruction"], seed=seed,
                inference_timesteps=QUALITY_STEPS, language=language,
            ))
            used = result.seed if isinstance(result.seed, int) else seed
            with tempfile.TemporaryDirectory() as tmp:
                wav = Path(tmp) / "take.wav"
                save_wav(result.audio, result.sample_rate, str(wav))
                take = store.add_take(voice_id, used, wav, text, result.model_version)
            made.append(take)
            print(f"{voice_id}  seed {take.seed}  {take.path}")
    return made


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Lock the ready-made voices with a kept take.")
    sub = parser.add_subparsers(dest="command", required=True)
    takes = sub.add_parser("takes", help="make takes to listen to")
    which = takes.add_mutually_exclusive_group(required=True)
    which.add_argument("--voice", action="append", choices=[p["id"] for p in PRESET_VOICES])
    which.add_argument("--all", action="store_true")
    takes.add_argument("--count", type=int, default=3)
    takes.add_argument("--language", choices=ANCHOR_LANGUAGES, default="km")
    sub.add_parser("list", help="show kept and waiting takes")
    keep = sub.add_parser("keep", help="keep one take as the voice's anchor")
    keep.add_argument("voice", choices=[p["id"] for p in PRESET_VOICES])
    keep.add_argument("seed", type=int)
    remove = sub.add_parser("remove", help="go back to the description for a voice")
    remove.add_argument("voice", choices=[p["id"] for p in PRESET_VOICES])
    args = parser.parse_args(argv)

    store = get_anchor_store()
    if args.command == "takes":
        if not 1 <= args.count <= 10:
            parser.error("--count must be 1 to 10")
        ids = [p["id"] for p in PRESET_VOICES] if args.all else args.voice
        make_takes(ids, args.count, args.language)
    elif args.command == "list":
        for preset in PRESET_VOICES:
            anchor = store.get(preset["id"])
            kept = f"kept seed {anchor.seed}" if anchor else "not locked"
            waiting = ", ".join(str(t.seed) for t in store.takes(preset["id"])) or "none"
            print(f"{preset['id']:<16} {kept:<22} waiting takes: {waiting}")
    elif args.command == "keep":
        try:
            anchor = store.keep(args.voice, args.seed)
        except FileNotFoundError:
            print(f"No take with seed {args.seed} for {args.voice}. Run 'list' to see the takes.", file=sys.stderr)
            return 1
        print(f"{args.voice} is locked to the take with seed {anchor.seed}.")
    elif args.command == "remove":
        print(f"{args.voice}: " + ("unlocked." if store.remove(args.voice) else "was not locked."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
