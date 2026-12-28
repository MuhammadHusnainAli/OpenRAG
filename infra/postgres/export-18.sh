#!/bin/sh
# PostgreSQL 19 can't open the files of version 18. If there is a volume with those, write
# their content to a dump, which import-18.sh loads into the new server. The old volume
# stays as it is. Does nothing on a new installation or after the upgrade.
set -eu
old=/var/lib/postgresql/18/docker      # volume pgdata
new=/new                                # volume pgdata19
dump=$new/upgrade/from-18.dump

[ -s "$old/PG_VERSION" ] || exit 0
[ ! -s "$new/19/docker/PG_VERSION" ] || exit 0
[ ! -s "$dump" ] || exit 0

if pg_isready -q -h postgres -t 3; then
    echo "The old database is still running. Stop it first: docker compose stop" >&2
    exit 1
fi
echo "Exporting the PostgreSQL 18 data. This can take a while."
mkdir -p "$new/upgrade"
chown postgres "$new/upgrade"
gosu postgres pg_ctl -D "$old" -o "-c listen_addresses=''" -w -t 300 start
trap 'gosu postgres pg_ctl -D "$old" -m fast -w stop' EXIT
# under another name until it is complete, so a half-written dump is never loaded
gosu postgres pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f "$dump.part"
gosu postgres pg_restore -l "$dump.part" > /dev/null
mv "$dump.part" "$dump"
echo "Done."
