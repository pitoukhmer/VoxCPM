# VoxCPM — Development Log & Feature Reference

**Project:** VoxCPM TTS (Text-to-Speech) SaaS  
**Stack:** Python · Gradio · FastAPI · VoxCPM2 Model (openbmb/VoxCPM2)  
**Local URL:** http://localhost:8808  
**Production URL:** http://your-server:8000 (via server.py + Docker)  
**Last Updated:** 2026-08-13

---

## What Is VoxCPM

A multilingual AI text-to-speech studio built on the VoxCPM2 model from ModelBest/OpenBMB. Designed to serve content creators and local business owners — especially Khmer-speaking audiences in Cambodia — who need professional voiceovers, ads, storytelling, and multi-character film audio without technical knowledge.

---

## Architecture

```
server.py (production entry — port 8000)
├── FastAPI REST API (/api/*)         ← for external services & integrations
│   └── api.py
├── Gradio UI (3 tabs, mounted on /)  ← user interface
│   └── app.py
└── VoxCPMDemo (shared model singleton in memory)

src/voxcpm/
├── storage.py          ← VoiceProfile save/load/delete (data/profiles/)
├── script_parser.py    ← [Character] tag script parser with gap themes
└── audio_assembler.py  ← stitch audio clips with silence gaps

data/                   ← persistent storage (mount as Docker volume)
├── profiles/           ← saved voice profiles + reference audio WAVs
└── outputs/            ← generated audio files

Dockerfile + docker-compose.yml ← one-command cloud deployment
```

---

## All Features Built

### Tab 1 — 🎙️ Generate (Single TTS)

| Feature | How to Use |
|---------|-----------|
| **Voice Design** | No audio needed — describe the voice in Control Instruction |
| **Controllable Cloning** | Upload reference audio + optional style instruction |
| **Ultimate Cloning** | Toggle on → auto-transcribes reference audio → continues from it |
| **S-Voice Presets** | Dropdown: Man/Woman/Senior/Young Girl + variants |
| **Voice Style & Emotion** | Storyteller, Dramatic, Calm, Energetic, Whispering, etc. |
| **Language Selector** | 12 languages: Khmer, English, Chinese, Japanese, Korean, Spanish, French, German, Vietnamese, Thai, Russian, Arabic |
| **Auto-Translate** | Switch language → text auto-translates via Google Translate |
| **Translate Button** | Manual translate of current text to selected language |
| **Voice Input (Dictation)** | Record your voice → transcribed to Target Text via ASR |
| **Character Counter** | Shows chars / words in real time |
| **Advanced Settings** | CFG scale, DiT steps, Seed control, Reference audio denoising |

### Tab 2 — 🎭 Voice Library

| Feature | How to Use |
|---------|-----------|
| **Create New Profile** | Enter name, description, pick S-Voice + Style OR write custom Control Instruction, optionally upload reference audio for cloning |
| **Preview Voice** | Click ▶ Preview before saving to hear the voice |
| **Save New Profile** | Click 💾 Save New Profile — stored persistently in data/profiles/ |
| **Edit Existing Profile** | Copy ID from table → paste in "Profile ID to edit" → click ✏️ Load Profile to Edit → all fields auto-fill → edit → click 💾 Update Profile |
| **Clear Form / New Mode** | Click 🆕 Clear Form / New Profile to reset back to create mode |
| **Delete Profile** | Copy ID from table → paste in Delete section → click 🗑️ Delete Profile |
| **Refresh List** | Click 🔄 Refresh List to reload the profiles table |

**Note:** Profile IDs shown as first 8 characters in the table. Full ID stored in `data/profiles/{full-id}/meta.json`.

### Tab 3 — 📽️ Script Studio (Multi-Character)

| Feature | How to Use |
|---------|-----------|
| **Script Format** | Use `[CharacterName] dialogue` per line. `# Scene N: Title` for scene breaks. Blank lines = natural pause. Untagged lines → Narrator. |
| **Story Theme** | Controls silence gap timing between lines: default / drama / action / commercial / children |
| **Parse Script** | Click 🔍 Parse Script — auto-detects all character names, fills slots |
| **Assign Voices** | Each detected character gets a dropdown → pick from Voice Library |
| **Generate Full Script** | Click 🎬 Generate Full Script Audio → generates each line in order with the assigned voice → assembles into one audio file |
| **Generation Log** | Shows per-line status (✅ ok / ❌ error) + total duration |
| **Assembled Audio** | Preview the full assembled audio directly in browser |
| **Saved To** | Shows full file path for the output WAV |

#### Gap Timing by Theme

| Theme | Same Character | Different Character | Blank Line | Scene Break |
|-------|---------------|--------------------|-----------:|------------|
| default | 0.3s | 0.5s | 0.8s | 1.2s |
| drama | 0.5s | 0.7s | 1.2s | 2.0s |
| action | 0.15s | 0.25s | 0.5s | 0.8s |
| commercial | 0.2s | 0.3s | 0.5s | 0.6s |
| children | 0.4s | 0.6s | 1.0s | 1.5s |

#### Example Script Format

```
# Scene 1: The Kitchen

[Narrator] Selena smiled warmly, placing her backpack on the desk.
[Selena] That is what counting is all about, Koda. Let's start with something delicious.
[Koda] Ready!
[Selena] One, two, three honey biscuits!
[Koda] That means one for you, one for me, and one to share!

# Scene 2: The Garden

[Narrator] They walked outside into the bright afternoon sun.
[VO] Brought to you by VoxCPM — giving every story a voice.
```

---

## REST API Reference

Base URL: `http://localhost:8000` (or your cloud server)  
API Docs: `http://localhost:8000/docs` (auto-generated Swagger)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Server health check |
| POST | `/api/generate` | Single line TTS generation |
| GET | `/api/profiles` | List all voice profiles |
| POST | `/api/profiles` | Create voice profile (multipart form) |
| DELETE | `/api/profiles/{id}` | Delete a profile |
| GET | `/api/profiles/{id}/audio` | Stream reference audio |
| POST | `/api/generate-script` | Multi-character script → assembled WAV |
| GET | `/api/download/{filename}` | Download generated WAV |
| GET | `/api/themes` | List gap themes |

### Example API call (generate single line)

```bash
curl -X POST http://localhost:8000/api/generate \
  -H "Content-Type: application/json" \
  -d '{
    "text": "Hello, this is VoxCPM speaking.",
    "control_instruction": "A warm, friendly woman in her 30s",
    "cfg_value": 2.0,
    "inference_timesteps": 10
  }'
```

### Example API call (generate script)

```bash
curl -X POST http://localhost:8000/api/generate-script \
  -H "Content-Type: application/json" \
  -d '{
    "script": "[Selena] Hello Koda!\n[Koda] Hello Selena!",
    "theme": "children",
    "character_profiles": {
      "Selena": "full-profile-uuid-here",
      "Koda": "full-profile-uuid-here"
    }
  }'
```

---

## How to Run

### Local Development

```bash
# Start the Gradio UI on port 8808
.venv/bin/python app.py

# OR start the full production server (FastAPI + Gradio) on port 8000
.venv/bin/python server.py
```

### Cloud / Docker Deployment

```bash
# Build and run with GPU support
docker-compose up --build

# The app will be available at http://your-server-ip:8000
# data/ folder is mounted as a volume — voice profiles and outputs persist
```

### Recommended GPU Hosting Providers

| Provider | Notes |
|----------|-------|
| RunPod | GPU pods, supports Docker, affordable for inference |
| Vast.ai | Cheapest GPU rental, good for testing |
| DigitalOcean GPU Droplets | Managed, easy to set up |
| Lambda Labs | Good for longer-running services |

---

## Key Technical Decisions Made

| Decision | Choice | Reason |
|----------|--------|--------|
| Script format | `[CharacterName] dialogue` | Intuitive screenplay style, easy to parse |
| Gap timing | Theme-based adaptive | Drama needs long pauses, action needs fast pace, different contexts |
| Voice profiles | Store reference audio file + settings | Voices work across sessions, user can clone real people |
| Architecture | FastAPI + Gradio on one port | Portable Docker deployment, API available for external services, easy to swap UI later |
| Reference audio cap | 10 seconds max | VoxCPM2 only needs 3-8s to capture timbre; longer clips cause 3-5x slower generation |
| Khmer text limit | 50,000 chars | Byte-fallback tokenization (~3 tokens/char), backend auto-chunks |

---

## Business Use Cases

- **Short films & storytelling** — 5 characters + VO = 6 voice profiles, full script assembled in one click
- **Social media content** — Record a voiceover without recording equipment
- **Ads & commercials** — "commercial" theme for tight pacing, translate to 12 languages
- **Training materials** — Consistent narrator voice across multiple lessons
- **Local business VO** — Khmer TTS for Cambodian shops and ads
- **Client services** — Provide TTS as part of AI content training packages

---

## Files Reference

```
app.py               Main Gradio UI (3 tabs)
api.py               FastAPI REST backend
server.py            Production entry point (mounts both)
src/voxcpm/
  storage.py         VoiceProfile dataclass + ProfileStore
  script_parser.py   parse_script(), get_characters(), THEMES
  audio_assembler.py assemble(), save_wav()
  core.py            TTS chunking engine
  model/voxcpm2.py   VoxCPM2 model wrapper
data/
  profiles/          {uuid}/meta.json + reference.wav
  outputs/           Generated WAV files
Dockerfile           CUDA 12.1 + Python 3.11 + uv
docker-compose.yml   GPU service with volume mounts
assets/
  VoxCPM_Dev_Log.md  THIS FILE
```

---

## Script Studio — User Manual (Required Steps Before Generating)

| Step | Action | Why |
|------|--------|-----|
| **1. Create voice profiles** | Voice Library tab → upload reference audio (3–10 sec clear speech) per character | Reference audio = cloned voice. Without it, the model uses a seed-stable zero-shot voice (same character sound, less precise) |
| **2. Paste script** | Use `[CharacterName] dialogue` per line · `# Scene N:` for scene breaks | Untagged lines auto-become Narrator |
| **3. Parse Script** | Click 🔍 Parse Script, wait for character list | Detects all character names from the script |
| **4. Assign voices** | Pick a voice profile for each character in the dropdowns | `(No voice — use default)` = random different voice every line — avoid this |
| **5. Choose theme** | Select Story Theme (gap timing) | `children` = gentle pacing · `drama` = long pauses · `action` = fast |
| **6. Generate** | Click 🎬 Generate Full Script Audio | Pre-gen log shows `🎙️ voice clone` or `⚠️ zero-shot` per character |

### Voice Consistency — How It Works

| Voice Source | How to Set Up | Consistency |
|---|---|---|
| 🎙️ Voice Clone | Upload reference WAV in Voice Library | Best — clones the actual speaker |
| ⚠️ Zero-shot + Seed | No reference audio — uses stable seed from profile | Good — same voice every run for that character |
| ❌ No profile assigned | Dropdown = "(No voice — use default)" | Bad — random voice every single line |

**The seed-stable zero-shot mode was added in v1.3.1** (2026-08-13). Before this fix, all lines without reference audio used `seed=None`, producing a different random voice every line — resulting in 10–15+ different voice types across a 37-line script.

---

## Known Issues / Future Work

- [x] ~~Delete duplicate profiles (e.g. two "Narrator" entries) — use Delete by ID~~ ✅ Fixed v1.3.0
- [x] ~~Export individual clips as ZIP alongside assembled WAV~~ ✅ Fixed v1.3.0
- [x] ~~SRT/subtitle export matching each spoken line with timestamp~~ ✅ Fixed v1.3.0
- [x] ~~Multiple voices per script (10–15 random voices)~~ ✅ Fixed v1.3.1 — stable voice_seed per profile
- [ ] Progress bar per-line in Script Studio (currently shows at end)
- [ ] User authentication + credit system (Phase 2 SaaS)
- [ ] Cleaner non-technical UI for business owners (Phase 3)
- [ ] Character avatars / photo assignment in Script Studio
- [ ] Khmer tokenizer expansion (currently only 1 Khmer token `៛` in vocab)
- [ ] Upload reference audio for existing profiles that have none (Narrator, Koda, Selena, VO)

---

## Support

- Report issues: https://github.com/anthropics/claude-code/issues
- VoxCPM model: https://huggingface.co/openbmb/VoxCPM2
- Built with: Gradio, FastAPI, PyTorch, FunASR, deep-translator
