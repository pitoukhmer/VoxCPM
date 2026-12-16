# GPU worker readiness report

Date: 2026-12-16. Branch: `voxcpm-staging`. Everything below was checked on the developer's Mac only.
The VPS, DNS, the reverse proxy and GPU providers were not touched.

> Later the same day the worker was written: see `gpu-worker-implementation.md`. This report describes the state before that.

## Conclusion

**READY FOR MOCK UI DEPLOYMENT**

This covers the website and studio with test tones. Real voices need a GPU worker, which does not exist yet.

## Status

| # | Topic | Status |
|---|---|---|
| 1 | Current architecture | The KVM 2 is the control plane: website, API, sign-in, voices, jobs, limits, usage. A separate GPU worker would make the audio. See `current-architecture.md` |
| 2 | Updated UI | Design unchanged. Home, pricing, developers, sign-in, speech, script, voices and API pages work in mock mode. A "Test mode" notice says the audio is a tone |
| 3 | Frontend API base URL | Pages call the API on their own address, which is `https://tts.learnwithkoda.tech` in staging. Code samples show that address. Change it at build time with `VITE_PUBLIC_URL` |
| 4 | Mock API | Works in English and Khmer. Mock is now the default; the `cpu` Compose profile is mock unless it is switched off on purpose |
| 5 | Authentication | On. Missing, wrong or switched-off key: 401. Customer key on key management: 403. The key is never in the web bundle or browser storage |
| 6 | Queue | In-process, no new services. States: `queued`, `running`, `completed`, `failed`, `cancelled`. A restart loses unfinished jobs |
| 7 | Usage limits | Text length, audio length, jobs per customer, jobs at once and monthly audio, all checked before any audio is made. Audio and monthly limits are off until set |
| 8 | GPU worker contract | Version 1 written: `gpu-worker-contract.md`. Client tested against a fake worker only |
| 9 | Real GPU integration | **Not connected and not tested.** With `TTS_BACKEND=remote` and no address, requests get `503 gpu_worker_not_configured`, never mock audio |

## Tests

10. **Passed**
    - Backend: 215 tests (`pytest`), including 17 for the worker client and 9 for limits and records.
    - Frontend: TypeScript check and production build.
    - Docker: both Compose profiles are valid; the `linux/amd64` image builds and becomes healthy; about 280 MB used of the 1.5 GB limit;
      bound to 127.0.0.1; runs as a non-root user; stops cleanly; data survives a restart.
    - Container: health, ready, pages, English and Khmer mock audio, 401, 403, 400 for empty and oversized text, 404 for unknown
      voices, profiles and path traversal, voice upload with and without permission, wrong file type, broken audio.
    - Browser: sign-in, speech, script with subtitles, playback, downloads, voice upload with the permission box, limit messages.
    - Secrets: none found in the changes, tracked files, web bundle or container log.
11. **Failed**: none in the final run.
12. **Skipped**
    - A real GPU worker: none exists.
    - Frontend unit tests: the project has no runner for them. The pages were tested in a browser instead.
    - `https://tts.learnwithkoda.tech` itself: remote access was out of scope.
    - Whole-project formatting: new files and the service package follow `black`; older files were not reformatted, and older `flake8`
      style warnings (mostly long lines) remain.

The web bundle contains the text `http://localhost` twice. It is inside the React Router library, which uses it as a placeholder
when reading paths. No request goes there.

## 13. Remaining blockers

For mock UI deployment: none.

For real voices:
1. Build a worker that follows the contract, and test it on a GPU with Khmer and English.
2. Choose a provider and confirm how it handles customers' voice recordings.
3. Set `MONTHLY_AUDIO_SECONDS` and `MAX_AUDIO_SECONDS`, and a spending limit at the provider.

Before public traffic:
1. Add a request rate limit at the reverse proxy.
2. Make sure the proxy sends `X-Forwarded-Proto: https`, so the sign-in cookie is marked `Secure`.
3. Behind the proxy all visitors share the home page demo limit of 5 per hour, unless visitor addresses are passed through.
4. There is no payment system. Plans on the pricing page are not linked to limits.

## 14. VPS deployment command, for later

Not run. The settings file `/opt/voxcpm/.env.staging` needs no change.

```bash
cd /opt/voxcpm/app
docker tag voxcpm-cpu:latest voxcpm-cpu:rollback-0efcd7e
docker run --rm -v voxcpm_voxcpm-data:/d:ro -v /opt/voxcpm/backups:/b alpine tar czf /b/data-before-gpu-prep.tgz -C /d .
git fetch origin voxcpm-staging
git reset --hard origin/voxcpm-staging
docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu build
docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu up -d --no-build
```

Then check:

```bash
curl -fsS http://127.0.0.1:8200/ready   # must show "provider":"mock"
```

## 15. Rollback

```bash
cd /opt/voxcpm/app
git reset --hard 0efcd7e
docker tag voxcpm-cpu:rollback-0efcd7e voxcpm-cpu:latest
docker compose -p voxcpm --env-file /opt/voxcpm/.env.staging --profile cpu up -d --no-build
```

The data format did not change, so the data can stay. The older version ignores `data/usage/`.
