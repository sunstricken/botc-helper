#!/usr/bin/env bash
# Debian + Docker, one published port. Immutable GHCR digest deploy with candidate smoke test & auto-rollback.
set -Eeuo pipefail
umask 077

root="${BOTC_DEPLOY_ROOT:-/srv/botc-helper}"
name="${BOTC_CONTAINER_NAME:-botc-helper}"
port="${BOTC_PUBLIC_PORT:-8000}"
bind_address="${BOTC_BIND_ADDRESS:-127.0.0.1}"
mirror="${BOTC_GHCR_MIRROR:-}"
previous="${name}-previous"
candidate="${name}-candidate"
env_file="$root/.env"
runtime_dir="$root/runtime"

die() { printf '%s\n' "$*" >&2; exit 1; }
[[ "$root" == /* && "$root" != / ]] || die 'BOTC_DEPLOY_ROOT must be an absolute application directory'
[[ "$name" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,60}$ ]] || die 'Invalid container name'
[[ "$port" =~ ^[0-9]{1,5}$ && "$port" -ge 1 && "$port" -le 65535 ]] || die 'Invalid public port'
[[ "$bind_address" == 0.0.0.0 || "$bind_address" == 127.0.0.1 ]] || die 'Bind address must be 0.0.0.0 or 127.0.0.1'
[[ -z "$mirror" || "$mirror" =~ ^[a-zA-Z0-9.-]+$ ]] || die 'Invalid GHCR mirror host'
[[ -f "$env_file" ]] || die "Prepare $env_file first; see docs/DEPLOY_CICD.md"
mkdir -p "$runtime_dir"
command -v docker >/dev/null || die 'Docker is required'
command -v flock >/dev/null || die 'flock (util-linux) is required'

exec 9>"$root/deploy.lock"
flock -n 9 || die 'Another deployment is running'

exists() { docker container inspect "$1" >/dev/null 2>&1; }
owned() { [[ "$(docker container inspect --format '{{index .Config.Labels "io.botc.managed"}}' "$1")" == true ]]; }

probe_container() {
  local container="$1" expected_sha="${2:-}"
  docker exec -e "EXPECTED_SHA=$expected_sha" "$container" python - <<'PY'
import json, os, urllib.request

hz = json.loads(urllib.request.urlopen("http://127.0.0.1:8000/healthz", timeout=5).read())
assert hz.get("status") == "ok", f"unhealthy: {hz}"
expected = os.environ.get("EXPECTED_SHA", "").strip()
if expected:
    assert hz.get("release") == expected, f"release mismatch: {hz.get('release')} != {expected}"

wiki = json.loads(urllib.request.urlopen("http://127.0.0.1:8000/api/v1/wiki", timeout=5).read())
assert len(wiki.get("guides", {}).get("scripts", [])) == 3, "missing wiki scripts"
guided = [r for r in wiki.get("roles", []) if r.get("guide")]
assert len(guided) >= 72, f"expected >=72 guided roles, got {len(guided)}"
PY
}

wait_ready() {
  local container="$1" sha="${2:-}"
  for ((i=0; i<30; i++)); do
    if probe_container "$container" "$sha" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  return 1
}

operation="${1:-}"
if [[ "$operation" == rollback ]]; then
  exists "$previous" && owned "$previous" || die 'No managed previous release is available'
  image="$(docker container inspect --format '{{.Config.Image}}' "$previous")"
  sha="$(docker container inspect --format '{{index .Config.Labels "io.botc.release"}}' "$previous")"
  if [[ -z "$sha" ]]; then
    sha="$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image" 2>/dev/null || true)"
  fi
  [[ "$image" =~ ^[a-z0-9.-]+/[a-z0-9._/-]+@sha256:[a-f0-9]{64}$ ]] || die 'An immutable image digest is required for rollback'
elif [[ "$operation" == deploy ]]; then
  image="${2:-}" sha="${3:-}"
  [[ "$image" =~ ^ghcr\.io/[a-z0-9._/-]+@sha256:[a-f0-9]{64}$ ]] || die 'An immutable GHCR image digest is required'
else
  die 'Usage: deploy.sh deploy ghcr.io/OWNER/REPO@sha256:DIGEST COMMIT_SHA | rollback'
fi
[[ "$sha" =~ ^[a-f0-9]{40}$ ]] || die 'A full commit SHA is required'

old_moved=0
old_stopped=0
candidate_created=0
new_created=0
cleanup() {
  local result=$?
  trap - EXIT
  if (( candidate_created )); then docker rm -f "$candidate" >/dev/null || true; fi
  if (( old_moved )); then
    printf '%s\n' 'Deployment failed; restoring the previous container' >&2
    if (( new_created )); then
      docker logs --tail 50 "$name" >&2 || true
      docker rm -f "$name" >/dev/null || true
    fi
    if docker rename "$previous" "$name" && docker start "$name" >/dev/null && wait_ready "$name"; then
      printf '%s\n' 'Previous container restored' >&2
    else
      printf '%s\n' 'ROLLBACK FAILED: inspect the retained containers and Docker logs' >&2
      result=1
    fi
  elif (( old_stopped )); then
    docker start "$name" >/dev/null || result=1
  fi
  exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if exists "$candidate"; then die "Inspect leftover container $candidate before retrying"; fi
if exists "$previous"; then
  owned "$previous" || die "Container $previous is unmanaged"
  [[ "$(docker container inspect --format '{{.State.Running}}' "$previous")" == false ]] || die 'Previous container is still running'
fi

# Retained digest images also support offline manual rollback after the Actions token expires.
run_image="$image"
if [[ "$operation" == deploy && -n "$mirror" ]]; then
  mirror_image="${mirror}/${image#ghcr.io/}"
  printf 'Trying GHCR mirror %s ...\n' "$mirror_image"
  if docker image inspect "$mirror_image" >/dev/null 2>&1 || docker pull "$mirror_image"; then
    run_image="$mirror_image"
  else
    printf 'Mirror pull failed; falling back to direct %s ...\n' "$image" >&2
    docker image inspect "$image" >/dev/null 2>&1 || docker pull "$image"
  fi
else
  docker image inspect "$run_image" >/dev/null 2>&1 || docker pull "$run_image"
fi
actual_rev="$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$run_image" 2>/dev/null || true)"
[[ "$actual_rev" == "$sha" ]] || die "Image revision ($actual_rev) does not match requested commit ($sha)"

common=(
  --env-file "$env_file"
  --env "BOTC_RELEASE_SHA=$sha"
  --label io.botc.managed=true
  --label "io.botc.release=$sha"
  --memory 512m --memory-swap 512m --cpus 1 --pids-limit 128 --init
  --log-opt max-size=10m --log-opt max-file=3
)

# 1. Start isolated candidate container with tmpfs runtime dir (never touches live rooms)
candidate_created=1
docker run -d --name "$candidate" "${common[@]}" \
  --tmpfs /app/data/runtime:rw \
  "$run_image" >/dev/null
if ! wait_ready "$candidate" "$sha"; then
  docker logs --tail 50 "$candidate" >&2 || true
  die 'Candidate did not become ready; live container unchanged'
fi
probe_container "$candidate" "$sha" || die 'Candidate smoke check failed; live container unchanged'
docker rm -f "$candidate" >/dev/null
candidate_created=0

# 2. Gracefully stop live container (FastAPI lifespan persists active rooms) and rotate to previous
if exists "$name"; then
  if exists "$previous"; then docker rm "$previous" >/dev/null; fi
  old_stopped=1
  docker stop --time 15 "$name" >/dev/null
  docker rename "$name" "$previous"
  old_moved=1
fi

# 3. Start new live container and verify health & wiki
new_created=1
docker run -d --name "$name" --restart unless-stopped "${common[@]}" \
  --mount "type=bind,src=$runtime_dir,dst=/app/data/runtime" \
  -p "$bind_address:$port:8000" \
  "$run_image" >/dev/null
wait_ready "$name" "$sha" || die 'New live container did not become ready'
probe_container "$name" "$sha" || die 'New live container failed its smoke check'

old_moved=0
old_stopped=0
new_created=0
printf 'Deployed %s (%s)\n' "$sha" "$run_image"
printf 'Rollback command: BOTC_DEPLOY_ROOT=%q BOTC_CONTAINER_NAME=%q BOTC_PUBLIC_PORT=%q BOTC_BIND_ADDRESS=%q bash %q rollback\n' \
  "$root" "$name" "$port" "$bind_address" "$0"
