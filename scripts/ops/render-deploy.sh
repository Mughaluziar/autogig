#!/usr/bin/env bash
# Guarded Render deploy of the AutoGig API. Dry run unless --go. See docs/render-deploy-guard.md.
#   RENDER_API_KEY=... scripts/ops/render-deploy.sh <commit-sha> <backup-evidence.txt> [--go]
#   RENDER_API_KEY=... scripts/ops/render-deploy.sh --rollback <commit-sha> --go
set -euo pipefail
SERVICE="${RENDER_SERVICE_ID:-srv-dbuvhv6k1f9s73aqq6ng}"
API_URL="${API_URL:-https://autopilot-api-ybq7.onrender.com}"
die() { echo "REFUSED: $*" >&2; exit 1; }
[ -n "${RENDER_API_KEY:-}" ] || die "RENDER_API_KEY is not set"
render() { curl -fsS -H "Authorization: Bearer $RENDER_API_KEY" -H "Content-Type: application/json" "$@"; }

rollback=0
[ "${1:-}" = "--rollback" ] && { rollback=1; shift; }
sha="${1:-}"; [ -n "$sha" ] || die "no commit given"
sha="$(git rev-parse --verify "${sha}^{commit}")" || die "unknown commit"

if [ "$rollback" = 0 ]; then
  evidence="${2:-}"; [ -s "$evidence" ] || die "backup evidence file missing"
  for field in snapshot_id created_utc size status restore_tested_by; do
    grep -qE "^$field: *[^ <]" "$evidence" || die "evidence has no '$field:'"
  done
  grep -qiE "^status: *completed" "$evidence" || die "snapshot status is not Completed"
  created="$(sed -n 's/^created_utc: *//p' "$evidence")"
  age=$(( $(date -u +%s) - $(date -u -d "$created" +%s) ))
  [ "$age" -ge 0 ] && [ "$age" -le 86400 ] || die "snapshot is not from the last 24 hours"
  git fetch -q origin main
  git merge-base --is-ancestor "$sha" origin/main || die "commit is not on main"
fi

previous="$(render "https://api.render.com/v1/services/$SERVICE/deploys?limit=10" |
  python3 -c 'import json,sys; print(next(d["deploy"]["commit"]["id"] for d in json.load(sys.stdin) if d["deploy"]["status"]=="live"))')"
echo "Live now:   $previous"
echo "Deploying:  $sha"
echo "Rollback:   scripts/ops/render-deploy.sh --rollback $previous --go"
[ "${*: -1}" = "--go" ] || { echo "Dry run. Add --go to deploy."; exit 0; }

id="$(render -X POST "https://api.render.com/v1/services/$SERVICE/deploys" -d "{\"commitId\":\"$sha\"}" |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')"
for _ in $(seq 1 90); do
  sleep 10
  state="$(render "https://api.render.com/v1/services/$SERVICE/deploys/$id" | python3 -c 'import json,sys; print(json.load(sys.stdin)["status"])')"
  echo "  $state"
  case "$state" in
    live) curl -fsS "$API_URL/health"; echo; exit 0 ;;
    *failed|canceled|deactivated) die "deploy $id ended as $state (the previous deploy keeps serving)" ;;
  esac
done
die "timed out waiting for deploy $id"
