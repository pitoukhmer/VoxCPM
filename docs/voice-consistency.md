# Voice consistency: one voice, the same person on every line

Branch `koda-voice-consistency`. Nothing here is deployed.

## Why voices drifted

- The ready-made voices and voices described in words were only a description and a seed. VoxCPM2 makes up a
  described voice from scratch for every line, and the same seed does not hold the voice once the words change.
- Lines with more than one sentence were cut into pieces (about 50 characters for Khmer), and each piece was made separately.
- When the model rejected a take, it retried with seed + 1, which can change the voice.
- Uploaded recordings were sent without a transcript, so the model's strongest cloning mode (continuation) was never used.
- A style (for example "speaking calmly") was merged into the voice's description, so changing the style changed the voice.

## What a line does now

`src/voxcpm/voice_policy.py` decides this for both the GPU worker (`gpu_worker/engine.py`) and the model on this
computer (`app.py`), so the two always make the same choices:

| Voice | Line has a style? | Mode sent to VoxCPM2 |
|---|---|---|
| Recording (an upload or a kept take) with a transcript in the same script as the line | no | continuation: recording + transcript |
| Recording | yes, or no transcript, or a different script | reference: recording, plus the style as direction |
| Description only (not locked) | either | description + style, as before |

- A voice with a recording ("anchored") is made in **one pass** and is **never retried with another seed**.
- Lines up to `VOXCPM_SINGLE_PASS_MAX_CHARS` (default 300) are made in one pass for every voice. Longer text is
  still split into sentences, which is more stable for long passages.
- The seed is fixed per voice: the ready-made voice's seed, the saved voice's seed, or the seed of the kept take.
- A request's `control_instruction` (and the studio's style) is the direction for that line only. For an anchored
  voice the stored description is not added, because the sound comes from the recording.
- The worker contract is unchanged. Transcripts travel in the existing `voice.reference_text` field.

## Anchors

| Voice | Where its recording is | How it gets one |
|---|---|---|
| Ready-made (10 voices) | `data/anchors/<voice id>/anchor.wav` + `anchor.json` | The operator runs `scripts/anchor_voices.py` |
| Saved, described in words | `data/profiles/<id>/anchor.wav` | The owner clicks **Lock voice** on the Voices page, listens to takes, and keeps one |
| Saved, from a recording | `data/profiles/<id>/reference.wav` (as before) | Already anchored. A transcript is typed at upload, filled in by recognition, or added later in Edit |

A kept take is made by the model, not recorded from a person. It is stored apart from `reference.wav`, so the
consent, trial and privacy rules for recordings of real people still apply only to real recordings.
Changing the description of a locked described voice unlocks it, because the take no longer matches.
A broken ready-made anchor falls back to the description and is logged. A broken saved anchor is an error, so a
locked voice never becomes a different voice without anyone noticing.

### Locking the ready-made voices (operator)

Run this on the host that serves the website, with the same settings, after the GPU worker is updated:

```
python scripts/anchor_voices.py takes --all --count 3 --language km   # 30 takes, about 10 s each, on the GPU
python scripts/anchor_voices.py list
# listen to data/anchors/_takes/<voice>/<seed>.wav, then for each voice:
python scripts/anchor_voices.py keep deep-man <seed>
```

Test mode is refused. Nothing changes for customers until a take is kept. `remove <voice>` goes back to the description.
The anchor sentences are in `src/voxcpm/anchors.py`. **A Khmer speaker should check the Khmer sentence** before takes are made.

## Transcripts of uploads

- The add-voice form has an optional "What is said in the chosen part" field.
- Left blank, `VOXCPM_ASR=sensevoice` fills it in with SenseVoice (needs `funasr`) and marks it "auto" for the owner
  to check. SenseVoice does not understand Khmer, so Khmer transcripts must be typed. Recognition is off by default.
- Like the recording, the transcript is shown only to people who can edit the voice.

## API changes

| Call | Change |
|---|---|
| `POST /api/profiles` | New optional form field `reference_text` |
| `GET /api/catalog` | Each ready-made voice has `locked` |
| `GET /api/studio/voices` | `locked`; for the owner, `transcript` and `transcript_source` (recordings) or `take` (described voices) |
| `PATCH /api/studio/voices/{id}` | New `transcript`. A new `instruction` unlocks a described voice |
| `POST /api/studio/voices/{id}/take` | Job: makes a take from the description (`language` km/en, optional `seed`). Counts as usage |
| `POST /api/studio/voices/{id}/take/keep` | Keeps the waiting take as the voice's anchor |
| `GET /api/studio/voices/{id}/take/audio`, `/anchor/audio` | The waiting take (owner), the kept take (anyone who can use the voice) |

## Rollout order (not done)

1. Deploy the GPU worker from this branch. It is needed for one pass and no seed + 1 retries; the old worker accepts the
   new website's requests but keeps splitting and retrying.
2. Deploy the website from this branch.
3. Make and keep takes for the ready-made voices, then ask owners of described voices to lock them.
4. Listen to one voice across 20 script lines before and after.
