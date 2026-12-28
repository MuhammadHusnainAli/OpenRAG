#!/bin/sh
# Loads what export-18.sh saved into PostgreSQL 19, once. One transaction: it arrives
# completely or not at all, and after a failure the next start simply tries again.
set -eu
dump=/var/lib/postgresql/upgrade/from-18.dump
[ -s "$dump" ] || exit 0

export PGHOST=postgres PGUSER="$POSTGRES_USER" PGPASSWORD="$POSTGRES_PASSWORD" PGDATABASE="$POSTGRES_DB"
# assigned first: a failing command inside [ ... ] would not stop the script
empty=$(psql -v ON_ERROR_STOP=1 -Atc "SELECT to_regclass('public.users') IS NULL")
if [ "$empty" = t ]; then
    echo "Loading the PostgreSQL 18 data. This can take a while."
    # the dump grants rights to this login; migrations give it its password
    psql -v ON_ERROR_STOP=1 -qc "DO 'BEGIN CREATE ROLE openrag_app; EXCEPTION WHEN duplicate_object THEN END'"
    pg_restore --no-owner --single-transaction --exit-on-error -d "$PGDATABASE" "$dump"
    psql -qc "ANALYZE"
fi
# kept as a backup, like the old volume
mv "$dump" "$dump.loaded"
echo "Done."
