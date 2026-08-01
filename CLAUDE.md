# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

VoxCPM is a tokenizer-free TTS system that generates continuous speech representations via a
diffusion-autoregressive architecture (built on the MiniCPM-4 LM backbone), instead of discrete audio
tokens. The repo hosts two model generations side by side:

- **VoxCPM2** (`architecture: "voxcpm2"` in the model's `config.json`) — current/recommended, 2B params,
  30 languages, 48kHz output, supports Voice Design (text-only voice description) and Controllable Voice
  Cloning (isolated reference audio + optional style control), implemented in
  `src/voxcpm/model/voxcpm2.py`.
- **VoxCPM / VoxCPM1.5 / VoxCPM-0.5B** (`architecture: "voxcpm"`) — earlier releases, continuation-only
  cloning (reference + transcript, no isolated reference or design-from-text), implemented in
  `src/voxcpm/model/voxcpm.py`.

Which implementation loads is decided at runtime by `VoxCPM.__init__` in `src/voxcpm/core.py`, which
reads the `architecture` field from the model directory's `config.json` — never assume a codepath from
the model name alone.

## Commands

Install for development:
```bash
pip install -e ".[dev]"          # runtime deps + pytest, black, flake8, pre-commit
pip install -e ".[timestamps]"   # optional stable-ts based timestamp alignment
```
A `uv.lock` is committed at the repo root, so `uv sync` / `uv pip install -e ".[dev]"` also works.

Run tests (all tests use `importlib` to load individual modules with heavy deps like `torch` /
`transformers` stubbed out — they do not require model weights or a GPU):
```bash
pytest tests/                             # full suite
pytest tests/test_cli.py                  # one file
pytest tests/test_cli.py::test_name -q    # one test
```

Lint / format (config lives in `pyproject.toml`, line length 120):
```bash
black --check src tests scripts
flake8 src tests scripts
```

Run the CLI locally against the source tree:
```bash
python -m voxcpm.cli design --text "Hello world" --output out.wav
python -m voxcpm.cli clone --text "Hello" --reference-audio ref.wav --output out.wav
python -m voxcpm.cli validate --manifest data/train.jsonl   # sanity-check a training manifest
```

Run the Gradio web demo:
```bash
python app.py --port 8808 --device auto   # VoxCPM2-focused demo; app_old.py is the legacy VoxCPM1.5 demo
```

Fine-tuning (SFT or LoRA), driven by YAML configs under `conf/voxcpm_v{1,1.5,2}/`:
```bash
python scripts/train_voxcpm_finetune.py --config_path conf/voxcpm_v2/voxcpm_finetune_lora.yaml
python scripts/train_voxcpm_finetune.py --config_path conf/voxcpm_v2/voxcpm_finetune_all.yaml
python lora_ft_webui.py   # WebUI for LoRA training + inference, http://localhost:7860
```

## Architecture

### Package layout (`src/voxcpm/`)

- `core.py` — `VoxCPM`, the public entry point (`from_pretrained` / direct constructor). Dispatches to
  `VoxCPMModel` or `VoxCPM2Model` based on `config.json`, wires up the optional ZipEnhancer denoiser and
  text normalizer, and exposes `generate()` / `generate_streaming()` plus the LoRA management methods
  (`load_lora`, `unload_lora`, `set_lora_enabled`, `get_lora_state_dict`).
- `cli.py` — argparse-based CLI (`voxcpm` console script). Subcommands: `design` (no reference audio),
  `clone` (reference and/or prompt audio), `batch` (one line of text per output file), `validate` (checks
  a training manifest via `training/validate.py`). A legacy no-subcommand mode is still dispatched for
  backward compatibility (`_dispatch_legacy`) and prints a deprecation warning.
- `model/voxcpm.py`, `model/voxcpm2.py` — the two model classes (`VoxCPMModel`, `VoxCPM2Model`), each a
  `nn.Module` combining the submodules below, plus their own `VoxCPMConfig`/`LoRAConfig` pydantic models
  and `from_local()` / `_generate_with_prompt_cache()` / `build_prompt_cache()` implementations.
- `model/utils.py` — shared helpers: device/dtype resolution (`resolve_runtime_device`,
  `pick_runtime_dtype`), generation seeding, the Chinese-character tokenizer wrapper
  (`mask_multichar_chinese_tokens`), and `next_and_close`.
- `modules/` — the model building blocks:
  - `minicpm4/` — the MiniCPM-4 transformer backbone (`MiniCPMModel`, `MiniCPM4Config`, KV cache) used for
    both the text LM and the local encoder.
  - `locenc/` — `VoxCPMLocEnc`, a small MiniCPM4 encoder that pools per-frame acoustic latents into a
    single conditioning vector (prepends a learned special token, takes its output as the pooled
    representation).
  - `locdit/` — `VoxCPMLocDiT` / `VoxCPMLocDiTV2` (local diffusion transformer) and `unified_cfm.py`
    (conditional flow matching sampler with classifier-free guidance) — the diffusion decoder that turns
    LM hidden states back into acoustic latent frames.
  - `audiovae/` — `AudioVAE` (v1) / `AudioVAEV2` (v2, asymmetric encode/decode + built-in super-resolution
    for 48kHz output) — the latent space all generation happens in.
  - `layers/lora.py` — `LoRALinear` (drop-in replacement for `nn.Linear` that keeps the original
    `weight`/`bias` state-dict keys so pretrained checkpoints load unchanged, and adds `lora_A`/`lora_B`)
    and `apply_lora_to_named_linear_modules`, which walks a module tree and swaps matching `nn.Linear`
    submodules (by short name, e.g. `q_proj`, `v_proj`) in place. LoRA can be toggled on/off per-layer at
    runtime via a `scaling` buffer rather than reconstructing modules, specifically so it survives
    `torch.compile`.
  - `layers/scalar_quantization_layer.py` — scalar quantization layer used in the acoustic pipeline.
- `training/` — the fine-tuning stack used by `scripts/train_voxcpm_finetune.py`: `config.py` (YAML +
  `argbind` argument merging), `data.py` (HF `datasets`-based manifest loading, `HFVoxCPMDataset`,
  `build_dataloader`), `packers.py` (feature packing/batching), `accelerator.py` (distributed/AMP
  wrapper), `state.py` / `tracker.py` (checkpoint state, TensorBoard logging), `validate.py` (manifest
  validation shared by `voxcpm validate` and pre-training checks).
- `timestamps/` — optional post-generation word/char/segment alignment (`stable-ts` backend), invoked from
  the CLI via `--timestamps`.
- `utils/text_normalize.py` — `TextNormalizer`, used when `generate(..., normalize=True)`.
- `zipenhancer.py` — thin wrapper around the ModelScope `speech_zipenhancer` denoiser, used to clean
  prompt/reference audio when `denoise=True`.

### Generation pipeline

VoxCPM2 operates end-to-end in the latent space of AudioVAE V2 through a four-stage pipeline:
**LocEnc → TSLM → RALM → LocDiT** (encode acoustic context → autoregress over the MiniCPM-4 backbone →
refine → diffuse acoustic latents back out via flow matching), producing 48kHz audio directly (no
external upsampler). VoxCPM1.5/0.5B follow the same encoder→LM→diffusion-decoder shape but operate on
AudioVAE (v1) at 44.1kHz/16kHz and only support continuation-based cloning.

Two generation modes are combined by `core.py`:
- **Reference audio** (`reference_wav_path`) — structurally isolated timbre conditioning; VoxCPM2 only.
- **Prompt audio + transcript** (`prompt_wav_path` + `prompt_text`) — continuation-based cloning
  ("Ultimate Cloning"); supported by both model generations. The two can be combined on VoxCPM2 for
  higher similarity.
- **Voice Design** — no reference audio at all; a natural-language voice description is prepended to the
  target text in parentheses, e.g. `"(A young woman, gentle voice)Hello!"`. `cli.py`'s
  `build_final_text(text, control)` builds this string from `--control`; `core.VoxCPM._generate` does not
  do this itself — callers of the Python API must format the `(control)text` string themselves.

`core.VoxCPM._generate` is always a generator internally, even for non-streaming calls: `generate()` calls
`next_and_close()` (see `model/utils.py`) to pull exactly one item and then explicitly `.close()` the
generator. This is deliberate — closing partially-consumed generators explicitly (rather than relying on
GC) avoids deferred cleanup inside `torch.inference_mode()` contexts (see the comment referencing
OpenBMB/VoxCPM#256). Keep this pattern if you touch the generation path.

### Model selection & LoRA conventions

- Both `VoxCPMModel` and `VoxCPM2Model` carry their own `LoRAConfig` (pydantic) and `from_local()`
  constructor; `core.VoxCPM` treats them polymorphically and only branches on `isinstance(...,
  VoxCPM2Model)` where behavior genuinely differs (e.g. rejecting `reference_wav_path` on v1 models).
- LoRA weight checkpoints are typically a directory containing `lora_weights.ckpt` + `lora_config.json`;
  when only `lora_weights_path` is given (no explicit `lora_config`), `core.py` reads `lora_config.json`
  back out so `r`/`alpha` match what the checkpoint was trained with, falling back to
  `enable_lm=True, enable_dit=True, enable_proj=False` if no config file is present.
- `conf/voxcpm_v{1,1.5,2}/voxcpm_finetune_lora.yaml` configs mirror this: `lora:` block plus an optional
  `distribute: true` + `hf_model_id` to record a Hub id (instead of the local `pretrained_path`) as the
  LoRA's base model.

### Tests

Because the full stack pulls in `torch`, `transformers`, `huggingface_hub`, etc., most tests under
`tests/` avoid a real install by loading the module under test directly via
`importlib.util.spec_from_file_location` and injecting lightweight stub modules into `sys.modules` for
anything not under test (see the top of `tests/test_cli.py`, `tests/test_model_utils.py`,
`tests/test_lora_checkpoint_loading.py` for the pattern). Follow this pattern for new unit tests that
shouldn't require GPU/model weights; use real imports only for tests that genuinely need the full
dependency stack.
