#!/usr/bin/env bash
# Mac-side setup for voice-clinic: runbook steps 1, 3 (git) and 5. Safe to re-run.
set -euo pipefail
cd "$(dirname "$0")/.."
step() { printf "\n\033[1;34m==> %s\033[0m\n" "$*"; }
ok()   { printf "\033[0;32m    ok:\033[0m %s\n" "$*"; }

step "1/6 Homebrew"
if ! command -v brew >/dev/null 2>&1; then
  echo "Homebrew is not installed. Install it from https://brew.sh, then re-run this script."; exit 1
fi
ok "$(brew --version | head -1)"

step "2/6 Command-line tools (git, uv, node, jq, cloudflared, ngrok)"
for f in git uv node jq cloudflared; do
  brew list --formula "$f" >/dev/null 2>&1 || brew install "$f"
done
command -v ngrok >/dev/null 2>&1 || brew install ngrok
uv python install 3.12
command -v claude >/dev/null 2>&1 || curl -fsSL https://claude.ai/install.sh | bash
ok "tools installed"

step "3/6 Docker Desktop"
if ! command -v docker >/dev/null 2>&1; then brew install --cask docker; fi
if ! docker info >/dev/null 2>&1; then
  open -a Docker
  printf "    waiting for Docker to start"
  for _ in $(seq 1 90); do docker info >/dev/null 2>&1 && break; printf "."; sleep 2; done; echo
fi
docker info >/dev/null 2>&1 && ok "Docker is running" || { echo "Docker did not start. Open Docker Desktop, finish its setup, then re-run."; exit 1; }

step "4/6 Git repository"
if [ ! -d .git ]; then git init -b main; fi
[ -f .env ] || cp .env.example .env
if [ -z "$(git log --oneline -1 2>/dev/null)" ]; then
  git add -A
  git commit -q -m "chore: scaffold voice-clinic repo and setup config" \
    -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
fi
ok "$(git log --oneline -1)"

step "5/6 Pipecat environment (clinic-api)"
cd clinic-api
[ -f pyproject.toml ] || uv init --app --python 3.12 --name clinic-api --no-readme --vcs none
uv add "pipecat-ai[sarvam,google,webrtc]" fastapi "uvicorn[standard]" python-dotenv httpx twilio
uv run python -c "
from pipecat.services.sarvam.stt import SarvamSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pipecat.audio.vad.silero import SileroVADAnalyzer
print('pipecat ok')"
cd ..

step "6/6 Versions"
for c in "git --version" "uv --version" "node --version" "docker --version" "ngrok version" "cloudflared --version" "claude --version"; do
  printf "    %-22s %s\n" "${c%% *}" "$($c 2>&1 | head -1)"
done

printf "\n\033[1mDone.\033[0m Next: fill in .env (see specs/setup-runbook.md step 2), then run scripts/start-dograh.sh\n"
