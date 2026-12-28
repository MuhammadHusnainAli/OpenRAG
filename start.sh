#!/usr/bin/env bash
# Starts all of OpenRAG: UI, API, workers and data stores. Needs only Docker.
#
#   ./start.sh            build if needed, start, wait until everything is healthy
#   ./start.sh stop       stop everything (data is kept)
#   ./start.sh status     show the services
#   ./start.sh logs [service]
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

say()  { printf '%s\n' "$*"; }
fail() { printf 'Error: %s\n' "$*" >&2; exit 1; }

# value of KEY in .env (last one wins, like docker compose)
get() { sed -n "s/^$1=//p" .env | tail -n 1; }

# set KEY in .env; the value goes through the environment, so any character is safe
put() {
  local tmp; tmp=$(mktemp .env.XXXXXX)
  KEY=$1 VALUE=$2 awk '
    index($0, ENVIRON["KEY"] "=") == 1 { if (!done) print ENVIRON["KEY"] "=" ENVIRON["VALUE"]; done = 1; next }
    { print }
    END { if (!done) print ENVIRON["KEY"] "=" ENVIRON["VALUE"] }' .env > "$tmp"
  mv "$tmp" .env
  chmod 600 .env
}

random_hex() { od -An -N"$1" -tx1 /dev/urandom | tr -d ' \n'; }

need_docker() {
  command -v docker >/dev/null || fail "Docker is not installed. See https://docs.docker.com/get-docker/"
  docker compose version >/dev/null 2>&1 || fail "Docker Compose v2 is missing. See https://docs.docker.com/compose/install/"
  docker info >/dev/null 2>&1 || fail "Docker is not running, or you may not use it. Start Docker and try again."
}

configure() {
  if [ ! -f .env ]; then
    # databases remember the password they were created with
    if docker volume inspect openrag_pgdata >/dev/null 2>&1; then
      fail ".env is missing, but there is data from an earlier installation. Restore that .env,
       or delete the old data for good with: docker volume rm openrag_pgdata openrag_rabbitmqdata openrag_qdrantdata openrag_uploads"
    fi
    (umask 077; cp .env.example .env)
    chmod 600 .env
    say "Created .env."
  fi
  # only ever fills in blanks
  local entry key
  for entry in SECRET_KEY:32 POSTGRES_PASSWORD:24 RABBITMQ_PASSWORD:24 QDRANT_API_KEY:24 APP_DB_PASSWORD:24; do
    key=${entry%%:*}
    if [ -z "$(get "$key")" ]; then put "$key" "$(random_hex "${entry##*:}")"; say "Generated $key."; fi
  done
  if [ -z "$(get LLM_API_KEY)" ]; then
    local api_key=""
    if [ -t 0 ]; then
      read -rsp "API key for $(get LLM_MODEL) (Enter to skip): " api_key; echo
    fi
    if [ -n "$api_key" ]; then
      put LLM_API_KEY "$api_key"
      [ -n "$(get EMBEDDING_API_KEY)" ] || put EMBEDDING_API_KEY "$api_key"
    else
      say "Note: LLM_API_KEY and EMBEDDING_API_KEY are empty in .env. The app starts, but it can't"
      say "      read documents or answer until you set them and run ./start.sh again."
    fi
  fi
}

start() {
  need_docker
  configure
  say "Building and starting. The first time takes several minutes."
  if ! docker compose up -d --build --wait --wait-timeout 300 frontend worker bulk-worker beat admin-frontend; then
    docker compose ps -a
    fail "Something did not start. Look at: ./start.sh logs"
  fi
  local port url; port=$(get WEB_PORT); url=$(get PUBLIC_URL)
  say ""
  say "OpenRAG is running at ${url:-http://localhost:${port:-5000}}"
  say "Stop it with ./start.sh stop"
}

case "${1:-start}" in
  start)  start ;;
  stop)   need_docker; docker compose down ;;
  status) need_docker; docker compose ps -a ;;
  logs)   need_docker; shift; docker compose logs -f --tail 200 "$@" ;;
  *)      sed -n '2,7s/^# \{0,1\}//p' "$0"; exit 2 ;;
esac
