# Koda Voice web app

The website, customer studio and admin hub live in `web/` (React, Tailwind, Vite).
`server.py` serves the website and studio; `admin_server.py` serves the admin hub.

## Run it

`./start_all.sh` builds the web app when needed, then starts the admin hub and the server.
To build by hand: `cd web && npm ci && npm run build`. The Docker images build it themselves.

The Docker images leave the admin hub out. The address in the code samples is `https://tts.learnwithkoda.tech`;
build with `VITE_PUBLIC_URL=...` to change it. Pages call the API on their own address, so they always match the site they are on.

While changing the design: `cd web && API=http://localhost:8000 npm run dev`.

## Pages

| Address | What it is |
|---|---|
| `/`, `/pricing`, `/developers` | Public website, Khmer and English |
| `/login` | Sign in with an access key |
| `/studio` | Speech, script studio, voices, projects, history, API and usage |
| `http://localhost:8809` | Admin hub: services, customers, shared voices, website settings, logs |

## How access works

- An access key is also the API key. Signing in sets a signed, HTTP-only cookie for 30 days.
  Disabling or deleting the key ends its sessions at once.
- A **customer** key sees its own voices, projects and history, plus shared voices.
  An **admin** key sees everything and can manage keys. Keys made before roles existed are customers.
- Voices saved before this version are shared with every customer until switched off in Admin > Voices.
- Usage (characters and minutes) is recorded per key in `data/activity/`. Optional limits are set on the server:
  see `voxcpm-configuration.md`. Plans on the pricing page are not linked to limits, and there is no payment system.
- The home page demo is limited to 5 recordings per visitor and 60 in total per hour.
  Behind a proxy that hides visitor addresses, all visitors share the limit of 5.
- With no keys and `VOXCPM_REQUIRE_AUTH=auto`, the studio is open. Use `true` on any public server.

## Where to change things

- Colours and fonts: `web/src/index.css`
- Ready-made voices, styles, languages: `src/voxcpm/voice_catalog.py`
- Wording: each text is written as `t("English", "ខ្មែរ")` beside where it is shown
- Name, contact link, prices, demo: Admin > Website

The original Gradio screen has no login, so the server no longer shows it.
Start "Classic studio" in the admin hub to use it on your own computer.
It still has two tools the new studio does not: dictation and transcript-guided cloning.
