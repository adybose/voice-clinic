# Voice Clinic Interpreter — Setup Runbook

Nov 29, 2026 · @Aditya B

## Overview

About 2–3 hours of setup gets you one repository, Dograh answering a test call, a Pipecat environment that can reach Sarvam and Gemini, a public Twilio number, and Claude Code connected to Dograh. After that, a single kickoff prompt can build the app. Design reference: the [requirements and system design doc](https://claude.ai/artifact/Uy5CDYjPG3RfoCpoKvf4Lc).

**One repository, everything in it.** Dograh is not forked or vendored. Its official compose file and start script live in `infra/dograh/`, and the booking and post-visit agents are kept as exported JSON in `dograh/workflows/`.

```
voice-clinic/
  clinic-api/          FastAPI + SQLite + Pipecat interpreter (uv project)
  doctor-app/          React + Vite PWA
  infra/dograh/        Dograh docker-compose.yaml, start_docker.sh, its own .env (gitignored)
  dograh/workflows/    exported agent definitions (JSON)
  specs/               requirements, design, tasks
  scripts/             seed, reset, start tunnels
  .claude/             settings.json, skills/
  CLAUDE.md
  .env.example         committed; .env is gitignored
```

**Ports on the Mac**

| Service | Port | Public tunnel |
| --- | --- | --- |
| Dograh UI | 3010 | No |
| Dograh API | 8000 (confirm in step 4) | Yes, for Twilio |
| Dograh MinIO | 9000 | No |
| Clinic API | 8100 (moved off 8000 to avoid Dograh) | No |
| Doctor app | 5173 | Yes, for HTTPS so the tablet mic works |

## Step 1 — Tools on the Mac (20 min)

Install everything with Homebrew, then confirm each tool prints a version.

```bash
brew install git uv node ngrok cloudflared jq
brew install --cask docker          # then open Docker Desktop once and let it start
uv python install 3.12             # Pipecat needs Python 3.11+; 3.12 recommended
curl -fsSL https://claude.ai/install.sh | bash   # Claude Code
```

```bash
git --version && uv --version && node --version && docker --version \
  && ngrok version && cloudflared --version && claude --version
```

Dograh runs Postgres, Redis, MinIO, its API and UI together. If its containers keep restarting, raise the memory limit in Docker Desktop's settings.

## Step 2 — Accounts and API keys (30 min)

Four accounts give you the keys below. Paste each into a password manager now; they go into `.env` in step 3.

| Service | What to do | You end up with |
| --- | --- | --- |
| Sarvam AI | Sign up on the Sarvam dashboard, create an API key; signup includes ₹100 free credit | `SARVAM_API_KEY` |
| Google AI Studio | Sign in at aistudio.google.com, choose *Get API key*, note the current Flash model name | `GEMINI_API_KEY`, `GEMINI_MODEL` |
| Twilio | Sign up, upgrade from trial (add a small balance), buy a number with Voice and SMS | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER` |
| ngrok | Sign up, copy the authtoken, claim the free static domain | `NGROK_AUTHTOKEN`, `NGROK_DOMAIN` |

```bash
ngrok config add-authtoken <NGROK_AUTHTOKEN>
```

**Twilio notes for India**

- Buy a US number for development. Twilio Indian numbers are restricted for domestic calls, so callers in India will be dialling an international number; that is fine for testing, and the in-browser Dograh call is the demo fallback.
- Upgrade from trial before testing. Trial accounts play a message at the start of calls and only reach verified numbers.
- Send yourself one test SMS from the Twilio console to your Indian mobile today. Messages to India can be filtered without DLT registration; if it does not arrive, the app will show the SMS text in its event log instead.
- Optional, for a later real demo: start number KYC with Vobiz, Plivo or Exotel now, since it can take a few days.

## Step 3 — Create the repository and .env (15 min)

Create only the folders and config now; Claude Code writes the code later.

```bash
mkdir voice-clinic && cd voice-clinic && git init
mkdir -p clinic-api doctor-app infra/dograh dograh/workflows specs scripts .claude/skills data/audio

cat > .gitignore <<'EOF'
.env
infra/dograh/.env
node_modules/
.venv/
__pycache__/
*.db
data/
.DS_Store
EOF
```

Create `.env.example` with the keys below, then copy it to `.env` and fill in real values. Only `.env.example` is committed.

```bash
# AI
SARVAM_API_KEY=
GEMINI_API_KEY=
GEMINI_MODEL=            # current Flash model name from AI Studio

# Telephony
TWILIO_ACCOUNT_SID=
TWILIO_AUTH_TOKEN=
TWILIO_PHONE_NUMBER=     # E.164, e.g. +1XXXXXXXXXX

# Dograh
DOGRAH_API_URL=http://localhost:8000
DOGRAH_API_KEY=          # created in step 4
DOGRAH_PUBLIC_URL=       # https://<your ngrok static domain>

# Clinic API and doctor app
CLINIC_API_PORT=8100
CLINIC_API_BASE_URL=http://localhost:8100
CLINIC_API_URL_FROM_DOCKER=http://host.docker.internal:8100
DOCTOR_APP_PUBLIC_URL=   # cloudflared URL from step 6

# Demo
HOSPITAL_NAME="City General Hospital"
DEMO_TIMEZONE=Asia/Kolkata
```

Put the [design doc](https://claude.ai/artifact/Uy5CDYjPG3RfoCpoKvf4Lc) in the repo so Claude Code can read it: download it as Markdown and save it as `specs/design.md`. Then make the first commit, and optionally push to a private GitHub repo (`gh repo create voice-clinic --private --source . --push`).

## Step 4 — Run Dograh, add providers, connect its MCP server (40 min)

The goal is a Hindi test call in the browser, and Claude Code able to see Dograh's agents. Commands come from Dograh's [README](https://github.com/dograh-hq/dograh) and [Docker guide](https://docs.dograh.com/deployment/docker).

**4a. Start Dograh**

```bash
cd infra/dograh
curl -o docker-compose.yaml https://raw.githubusercontent.com/dograh-hq/dograh/main/docker-compose.yaml
curl -o start_docker.sh https://raw.githubusercontent.com/dograh-hq/dograh/main/scripts/start_docker.sh
chmod +x start_docker.sh
ENABLE_TELEMETRY=false ./start_docker.sh   # writes infra/dograh/.env, then starts compose
docker compose ps                           # note the API service's host port
```

First start takes 2–3 minutes. The UI is at `http://localhost:3010`. If the API's host port is not 8000, update `DOGRAH_API_URL` in `.env`.

**4b. Add providers and a model configuration** ([guide](https://docs.dograh.com/configurations/inference-providers))

1. In the UI, open Providers and choose *Add Provider*: add Sarvam with `SARVAM_API_KEY` and Google with `GEMINI_API_KEY`.
2. Open Models and choose *Add Configuration*: STT = Sarvam, TTS = Sarvam Bulbul, LLM = Gemini Flash. Name it `clinic-hindi`.
3. If Sarvam or Gemini does not appear in your version, use Dograh's built-in stack for now and note it; Dograh's own docs don't list these two explicitly, although its code has provider modules for both.

**4c. Prove a call works**

Create a throwaway inbound agent with one node: "Greet the caller in Hindi and ask what health problem they have." Attach `clinic-hindi`, then use the in-browser test call and speak Hindi. You should hear a reply in Hindi.

**4d. API key and MCP server** ([guide](https://docs.dograh.com/integrations/mcp))

Create a key at `http://localhost:3010/api-keys` and put it in `.env` as `DOGRAH_API_KEY`. Then, from the repo root:

```bash
claude mcp add --transport http dograh http://localhost:8000/api/v1/mcp/ \
  --header "X-API-Key: <DOGRAH_API_KEY>"
claude mcp list        # dograh should show as connected
```

The default scope keeps the key in your user config, out of git. Through MCP, Claude Code can inspect agents, read node schemas, create workflows and save drafts. Publishing a draft is done in the Dograh UI.

## Step 5 — Pipecat environment and smoke tests (20 min)

This proves your keys work and the Pipecat pieces the interpreter needs are installed. Install details are from Pipecat's [docs](https://docs.pipecat.ai) (pipecat-ai 1.17.0, Python 3.11+).

```bash
cd clinic-api
uv init --app --python 3.12
uv add "pipecat-ai[sarvam,google,webrtc]" fastapi "uvicorn[standard]" python-dotenv httpx twilio

uv run python -c "
from pipecat.services.sarvam.stt import SarvamSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pipecat.audio.vad.silero import SileroVADAnalyzer
print('pipecat ok')"
```

**Check Gemini and its Hindi** (run from the repo root after `set -a; source .env; set +a`):

```bash
curl -s "https://generativelanguage.googleapis.com/v1beta/models/$GEMINI_MODEL:generateContent" \
  -H "x-goog-api-key: $GEMINI_API_KEY" -H "Content-Type: application/json" \
  -d '{"contents":[{"parts":[{"text":"Translate into simple spoken Hindi: Take one tablet before breakfast for five days."}]}]}' \
  | jq -r '.candidates[0].content.parts[0].text'
```

**Hear Sarvam end to end.** Run Pipecat's official Sarvam voice example (`examples/voice/voice-sarvam.py` in the [Pipecat repo](https://github.com/pipecat-ai/pipecat)) following its run instructions, and talk to it in Hindi from the browser. This is the same STT, TTS and WebRTC path the interpreter will use.

One design correction from the docs: Pipecat mutes user input while the bot speaks through `AlwaysUserMuteStrategy` (in `pipecat.turns.user_mute`), not an STT filter. The specs will use that.

## Step 6 — Tunnels and the Twilio number (25 min)

Twilio must reach Dograh over HTTPS, and the tablet needs HTTPS for the microphone. The Clinic API needs no tunnel: Dograh's containers reach it at `host.docker.internal:8100`.

**6a. Dograh's public URL (stable ngrok domain)**

```bash
ngrok http --url=$NGROK_DOMAIN 8000          # keep this terminal open
```

In `infra/dograh/.env`, set `PUBLIC_BASE_URL=https://<NGROK_DOMAIN>`, then restart with `docker compose up -d` from `infra/dograh`. Put the same URL in the root `.env` as `DOGRAH_PUBLIC_URL`.

**6b. Connect Twilio in Dograh** ([guide](https://docs.dograh.com/integrations/telephony/twilio))

1. Open `http://localhost:3010/telephony-configurations`, add a Twilio configuration with the Account SID and Auth Token.
2. Add your number in E.164 format and assign the test agent from step 4c as its inbound workflow. Save.
3. Saving should set the number's voice webhook automatically. If it doesn't, set it in the Twilio console: *A call comes in* → `https://<NGROK_DOMAIN>/api/v1/telephony/inbound/run`, method POST.
4. Call the number from your phone. The test agent should answer in Hindi.

**6c. HTTPS for the doctor app**

```bash
cloudflared tunnel --url http://localhost:5173   # prints https://<random>.trycloudflare.com
```

The quick-tunnel URL changes on every run, so update `DOCTOR_APP_PUBLIC_URL` each time. Two things the specs will tell Claude Code: Vite must allow that host (`server.allowedHosts`), and the app proxies `/api` to the Clinic API.

**Keep the tablet on the same Wi-Fi as the Mac.** The tunnel carries the page and the connection setup; the live audio itself flows over WebRTC directly between tablet and Mac. If the network blocks that, run the doctor app in the Mac's own browser at `http://localhost:5173` (the mic works on localhost) as the demo fallback.

## Step 7 — Prepare Claude Code (10 min)

Give Claude Code the commands it needs without asking every time, and keep it away from your secrets. Create `.claude/settings.json`:

```json
{
  "permissions": {
    "allow": [
      "Bash(uv:*)", "Bash(npm:*)", "Bash(npx:*)", "Bash(node:*)",
      "Bash(docker compose:*)", "Bash(curl:*)", "Bash(sqlite3:*)",
      "Bash(git status:*)", "Bash(git diff:*)", "Bash(git add:*)", "Bash(git commit:*)"
    ],
    "deny": ["Read(./.env)", "Read(./infra/dograh/.env)"]
  }
}
```

The app still reads `.env` at runtime; the deny rule only stops Claude Code from opening it.

Then start `claude` in the repo root, run `/mcp` and confirm `dograh` is connected. Don't run `/init`: the next step supplies these files, and the kickoff prompt points Claude Code at them.

| File | Purpose |
| --- | --- |
| `CLAUDE.md` | Stack, ports, commands, conventions, safety rules |
| `specs/requirements.md` | FR and NFR list with IDs |
| `specs/design.md` | Architecture, data model, API, Dograh tools |
| `specs/tasks.md` | M1–M8 broken into tasks with acceptance checks |
| `.claude/skills/` | Pipecat interpreter, Dograh workflows, Sarvam + Gemini usage |

## Ready-to-build checklist

Tick these before generating the kickoff prompt; each one is a thing Claude Code can't do for you.

- [ ] All tools print a version (step 1)
- [ ] `.env` filled: Sarvam, Gemini and model name, Twilio, Dograh key, ngrok domain (steps 2–4)
- [ ] Test SMS from Twilio arrived on your Indian mobile, or you've noted that it didn't (step 2)
- [ ] Repo created with folders, `.gitignore`, `.env.example` and `specs/design.md`; first commit made (step 3)
- [ ] Dograh UI on `localhost:3010`; Sarvam and Gemini added, or the fallback noted (step 4)
- [ ] Hindi test call works in Dograh's browser test (step 4)
- [ ] `claude mcp list` shows dograh connected (step 4)
- [ ] Pipecat import check prints `pipecat ok`; Gemini returns Hindi; the Sarvam example talks back (step 5)
- [ ] Calling the Twilio number from your phone reaches the Dograh test agent (step 6)
- [ ] Tablet opens a cloudflared HTTPS URL on the same Wi-Fi as the Mac (step 6)
- [ ] `.claude/settings.json` in place and `/mcp` checked in Claude Code (step 7)

If an import path in step 5 fails, Pipecat has moved it in your installed version; note it, and the specs will use the path that works.
