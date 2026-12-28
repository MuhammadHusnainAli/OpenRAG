#!/usr/bin/env bash
# Starts all of OpenRAG: UI, API, workers and data stores. Needs only Docker.
#
#   ./start.sh            build if needed, start, wait until everything is healthy
#   ./start.sh stop       stop everything (data is kept)
#   ./start.sh status     show the services
#   ./start.sh logs [service]
#   ./start.sh backup [folder]    save the database and the uploaded files
#   ./start.sh restore <folder>   replace the current data with a backup
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export MSYS_NO_PATHCONV=1      # Git Bash on Windows rewrites paths like /data otherwise
PROJECT=${COMPOSE_PROJECT_NAME:-openrag}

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
    if [ -n "$(docker volume ls -q --filter "name=^${PROJECT}_pgdata")" ]; then
      fail ".env is missing, but there is data from an earlier installation. Restore that .env.
       To start over instead, delete the old data for good with: docker compose --env-file .env.example down -v"
    fi
    (umask 077; cp .env.example .env)
    chmod 600 .env
    say "Created .env."
  fi
  # only ever fills in blanks
  local entry key
  for entry in SECRET_KEY:32 POSTGRES_PASSWORD:24 RABBITMQ_PASSWORD:24 QDRANT_API_KEY:24 APP_DB_PASSWORD:24 KONG_DB_PASSWORD:24; do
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

# Name what holds a port we need, before anything of ours is stopped or changed.
check_ports() {
  local entry port taken="" ours others holder
  ours=$(docker ps --filter "label=com.docker.compose.project=$PROJECT" --format '{{.Ports}}')
  others=$(docker ps --format '{{.Label "com.docker.compose.project"}}|{{.Names}}|{{.Ports}}' | grep -v "^$PROJECT|" || true)
  for entry in WEB_PORT:5000 API_PORT:5001 POSTGRES_PORT:5002 QDRANT_PORT:5003 RABBITMQ_PORT:5004 \
               RABBITMQ_UI_PORT:5005 ADMIN_PORT:5006 ADMIN_API_PORT:5007 KONG_ADMIN_PORT:5008 KONG_MANAGER_PORT:5009; do
    port=$(get "${entry%%:*}"); port=${port:-${entry##*:}}
    case "$ours" in *":$port->"*) continue ;; esac
    holder=$(printf '%s\n' "$others" | grep -F ":$port->" | head -n 1 | cut -d'|' -f2 || true)
    if [ -z "$holder" ] && (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then holder="another program"; fi
    [ -z "$holder" ] || taken="$taken
       $port (${entry%%:*}) is used by $holder"
  done
  [ -z "$taken" ] || fail "These ports are taken:$taken
       Stop what uses them, or set other ports in .env."
}

# PostgreSQL 19 takes the data over from 18 on the first start, which needs 18 stopped.
stop_old_postgres() {
  local id; id=$(docker compose ps -q postgres 2>/dev/null || true)
  [ -n "$id" ] || return 0
  case "$(docker inspect -f '{{.Config.Image}}' "$id")" in
    postgres:18*) say "Stopping the old version. Its data moves to PostgreSQL 19 now; the old copy is kept."
                  docker compose stop ;;
  esac
}

start() {
  need_docker
  configure
  check_ports
  say "Building and starting. The first time takes several minutes."
  docker compose build || fail "The images could not be built."
  stop_old_postgres
  if ! docker compose up -d --wait --wait-timeout 600 kong worker bulk-worker beat ||
     ! docker compose run --rm kong-config; then
    docker compose ps -a
    fail "Something did not start. Look at: ./start.sh logs"
  fi
  local port url; port=$(get WEB_PORT); url=$(get PUBLIC_URL)
  say ""
  say "OpenRAG is running at ${url:-http://localhost:${port:-5000}}"
  port=$(get ADMIN_PORT)
  say "Administration:       http://localhost:${port:-5006}/admin/ on this machine, or /admin/ at the address above"
  say "Stop it with ./start.sh stop"
}

in_postgres() { docker compose exec -T postgres sh -c "$1" </dev/null; }

backup() {
  need_docker
  local dir=${1:-backups/$(date +%Y%m%d-%H%M%S)}
  [ ! -e "$dir" ] || fail "$dir already exists."
  (umask 077; mkdir -p "$dir")
  in_postgres 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/openrag.dump && pg_restore -l /tmp/openrag.dump >/dev/null' \
    || fail "The database could not be saved. Is OpenRAG running?"
  docker compose cp postgres:/tmp/openrag.dump "$dir/database.dump"
  in_postgres 'rm /tmp/openrag.dump'
  docker compose cp backend:/data/uploads "$dir/uploads"
  say "Saved to $dir. Keep a copy of .env with it, but not in the same place."
  say "The search index is not in it: after a restore on a new server, run: docker compose exec backend python -m app.cli reindex"
}

restore() {
  need_docker
  local dir=${1:-} answer
  [ -s "$dir/database.dump" ] || fail "Name a backup folder: ./start.sh restore backups/<folder>"
  docker compose exec -T postgres true </dev/null 2>/dev/null || fail "Start OpenRAG first: ./start.sh"
  read -rp "This replaces everyone's current data with $dir. Type 'restore' to go on: " answer
  [ "$answer" = restore ] || fail "Nothing was changed."
  docker compose cp "$dir/database.dump" postgres:/tmp/openrag.dump
  in_postgres 'pg_restore -l /tmp/openrag.dump >/dev/null' || fail "The backup can't be read. Nothing was changed."
  docker compose stop backend worker bulk-worker beat admin-backend
  # into a new database first, so a failure leaves the current one as it is
  in_postgres 'set -e
    dropdb -U "$POSTGRES_USER" --if-exists restoring
    createdb -U "$POSTGRES_USER" restoring
    pg_restore -U "$POSTGRES_USER" -d restoring --no-owner --single-transaction --exit-on-error /tmp/openrag.dump
    rm /tmp/openrag.dump
    dropdb -U "$POSTGRES_USER" --if-exists --force before_restore
    psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres \
      -c "ALTER DATABASE \"$POSTGRES_DB\" RENAME TO before_restore" -c "ALTER DATABASE restoring RENAME TO \"$POSTGRES_DB\""' \
    || fail "The restore failed. The data from before is still there: ./start.sh starts it again."
  start
  if [ -d "$dir/uploads" ]; then
    docker compose cp "$dir/uploads/." backend:/data/uploads
    docker compose exec -T -u root backend chown -R appuser /data/uploads </dev/null
  fi
  say "Restored. The data from before is kept in the database before_restore until the next restore."
}

case "${1:-start}" in
  start)  start ;;
  stop)   need_docker; docker compose down ;;
  status) need_docker; docker compose ps -a ;;
  backup)  shift; backup "$@" ;;
  restore) shift; restore "$@" ;;
  logs)   need_docker; shift; docker compose logs -f --tail 200 "$@" ;;
  *)      sed -n '2,9s/^# \{0,1\}//p' "$0"; exit 2 ;;
esac
