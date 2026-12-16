#!/usr/bin/env bash
# Local demonstration stack with invented accounts and data (docs/demo-runbook-2026-12-14.md). Ctrl-C stops it.
# Nothing here reaches production: the database is a throwaway container, money modules are simulated, and the
# AI provider is replaced by canned replies and the job feed by one SAMPLE listing (scripts/qa/local-api.py).
#
# Once, on the demo laptop (needs Docker, Node 20+ and Python 3):
#   npm ci && npm i --no-save playwright && npx playwright install chromium
#   python3 -m venv backend/.venv && backend/.venv/bin/pip install -r backend/requirements.txt
# Then:
#   scripts/demo/local-demo.sh
# Overrides: PYTHON, PLAYWRIGHT_MODULE, CHROME.
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT=$PWD
PYTHON=${PYTHON:-$ROOT/backend/.venv/bin/python}
[ -x "$PYTHON" ] || { echo "No Python environment at $PYTHON (see the top of this script)."; exit 1; }
for port in 3100 8010 27019; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then echo "Port $port is already in use; stop that program first."; exit 1; fi
done

export BASE=http://localhost:3100 API=http://localhost:8010 HOOK=local-demo-hook OWNER_EMAIL=owner@example.test
LOGS=$(mktemp -d)
MONGO=autogig-demo-mongo-$$
WEB='' BACKEND=''
cleanup() {
  [ -n "$WEB" ] && kill "$WEB" 2>/dev/null
  [ -n "$BACKEND" ] && kill "$BACKEND" 2>/dev/null
  docker stop "$MONGO" >/dev/null 2>&1 || true
  echo "Stopped. Logs: $LOGS"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

wait_for() {
  curl -s --retry 60 --retry-connrefused --retry-delay 1 -o /dev/null "$1" || { echo "$1 did not start; see $LOGS"; exit 1; }
}

docker run -d --rm --name "$MONGO" -p 127.0.0.1:27019:27017 mongo:7 >/dev/null

echo "Building the website..."
BACKEND_API_URL=$API npm run build >"$LOGS/build.log" 2>&1 || { echo "Build failed; see $LOGS/build.log"; exit 1; }

(cd backend && exec env -u CIRCLE_API_KEY ENVIRONMENT=test MONGODB_URI=mongodb://127.0.0.1:27019 \
  MONGODB_DB=autogig_browser_qa_demo AI_LOG="$LOGS/ai.log" SECRET_KEY=local-demo-secret-key-that-is-32-characters-long \
  OWNER_EMAILS=$OWNER_EMAIL EMAIL_VERIFICATION=false INBOUND_EMAIL_DOMAIN=in.example.test INBOUND_EMAIL_PLATFORMS=upwork,fiverr,freelancer.com \
  INBOUND_EMAIL_WEBHOOK_SECRET=$HOOK SEED_DEMO_DATA=false DEMO_SAMPLE_FEED=1 SIMULATED_MODULES=all TRUSTED_PROXY_HOPS=0 \
  CORS_ORIGINS=$BASE PYTHONPATH=. "$PYTHON" "$ROOT/scripts/qa/local-api.py") >"$LOGS/api.log" 2>&1 &
BACKEND=$!
node_modules/.bin/next start -p 3100 >"$LOGS/web.log" 2>&1 &
WEB=$!
wait_for $API/health
wait_for $BASE/

echo "Seeding invented demo data..."
node scripts/qa/demo-seed.mjs
node scripts/qa/crypto-pools-seed.mjs
printf '\nDemo ready at %s (all data invented). Press Ctrl-C to stop.\n' "$BASE"
wait "$WEB"
