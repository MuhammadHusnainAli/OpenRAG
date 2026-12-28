#!/usr/bin/env bash
# Starts all of OpenRAG: UI, API, workers and data stores. Needs only Docker.
#
#   ./start.sh            build if needed, start, wait until everything is healthy
#                         (stops what else uses its ports, see FREE_PORTS in .env)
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

PORTS="WEB_PORT:5000 API_PORT:5001 POSTGRES_PORT:5002 QDRANT_PORT:5003 RABBITMQ_PORT:5004
       RABBITMQ_UI_PORT:5005 ADMIN_PORT:5006 ADMIN_API_PORT:5007 KONG_ADMIN_PORT:5008 KONG_MANAGER_PORT:5009"

on_windows() { case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) true ;; *) false ;; esac; }

# process ids that listen on port $1; nothing when they belong to somebody else
listeners() {
  if on_windows; then
    netstat -ano | tr -d '\r' | awk -v p=":$1" '$4 == "LISTENING" && substr($2, length($2) - length(p) + 1) == p { print $5 }'
  elif command -v lsof >/dev/null; then lsof -nP -t -iTCP:"$1" -sTCP:LISTEN 2>/dev/null
  elif command -v ss >/dev/null; then ss -H -ltnp "sport = :$1" 2>/dev/null | grep -o 'pid=[0-9]*' | cut -d= -f2
  fi | sort -u || true
}

process_name() {
  if on_windows; then tasklist /FI "PID eq $1" /FO CSV /NH | cut -d'"' -f2
  else ps -o comm= -p "$1" | sed 's|.*/||'; fi
}

# What else uses a port we need, one per line: port|kind|id|name. Kind is container,
# program or fixed (can't be stopped by us).
port_holders() {
  local entry port running found pid name kind
  running=$(docker ps --format '{{.Label "com.docker.compose.project"}}|{{.Names}}|{{.Ports}}')
  for entry in $PORTS; do
    port=$(get "${entry%%:*}"); port=${port:-${entry##*:}}
    found=$(printf '%s\n' "$running" | grep -F ":$port->" || true)
    if [ -n "$found" ]; then
      printf '%s\n' "$found" | grep -q "^$PROJECT|" ||
        printf '%s\n' "$found" | awk -F'|' -v p="$port" '{ print p "|container|" $2 "|the container " $2 }'
      continue
    fi
    found=$(listeners "$port")
    for pid in $found; do
      name=$(process_name "$pid" || true); kind=program
      # ending one of these would take down Docker or the system, not free a port
      case "$name" in
        ""|com.docker*|docker*|Docker*|containerd*|vpnkit*|colima*|lima*|qemu*|rootlessport*|slirp4netns*|pasta*) kind=fixed ;;
        wsl*|vmmem*|svchost*|System|"System Idle"*|services.exe|lsass.exe|systemd*|launchd|init|sshd*|ControlCe*) kind=fixed ;;
      esac
      [ "$pid" -gt 4 ] || kind=fixed
      echo "$port|$kind|$pid|$name (process $pid)"
    done
    if [ -z "$found" ] && (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
      echo "$port|fixed|0|a program of another user"
    fi
  done
}

show_holders() { printf '%s\n' "$1" | awk -F'|' '{ print "       " $1 ": " $4 }'; }
of_kind() { printf '%s\n' "$2" | awk -F'|' -v k="$1" '$2 == k { print $3 }' | sort -u | tr '\n' ' '; }

# Before the build: is there something in the way that we may not stop?
check_ports() {
  local holders; holders=$(port_holders)
  [ "$(get FREE_PORTS)" = false ] || holders=$(printf '%s\n' "$holders" | grep '|fixed|' || true)
  [ -z "$holders" ] || fail "These ports are taken:
$(show_holders "$holders")
       Stop what uses them, or set other ports in .env."
}

# After the build, so nothing is stopped for a version that doesn't build.
free_ports() {
  local holders containers i
  holders=$(port_holders)
  [ -n "$holders" ] || return 0
  check_ports
  say "Stopping what uses our ports:"
  show_holders "$holders"
  containers=$(of_kind container "$holders")
  if [ -n "$containers" ]; then
    # shellcheck disable=SC2086
    docker stop $containers >/dev/null
    say "       Their data is kept. To start them again, stop OpenRAG or change its ports, then:"
    say "       docker start $containers"
  fi
  for i in $(of_kind program "$holders"); do
    if on_windows; then taskkill /F /PID "$i" >/dev/null 2>&1 || true; else kill "$i" 2>/dev/null || true; fi
  done
  for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
    holders=$(port_holders)
    [ -n "$holders" ] || return 0
    if [ "$i" = 10 ] && ! on_windows; then      # it had five seconds to end by itself
      # shellcheck disable=SC2046
      kill -9 $(of_kind program "$holders") 2>/dev/null || true
    fi
    sleep 0.5
  done
  fail "These ports are still taken:
$(show_holders "$holders")
       It may belong to another user, or something starts it again. Stop it, or set other ports in .env."
}

# A start that failed on a taken port can leave containers that run without a network.
# They hold no data, so they are simply made again.
remove_stranded() {
  local id
  for id in $(docker ps -aq --filter "label=com.docker.compose.project=$PROJECT"); do
    case "$(docker inspect -f '{{.HostConfig.NetworkMode}}|{{len .NetworkSettings.Networks}}' "$id")" in
      none*) ;;
      *"|0") docker rm -f "$id" >/dev/null ;;
    esac
  done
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
  free_ports
  remove_stranded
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
  *)      sed -n '2,10s/^# \{0,1\}//p' "$0"; exit 2 ;;
esac
