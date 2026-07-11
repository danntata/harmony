#!/bin/bash
# Runs once at first database init (docker-entrypoint-initdb.d).
# The app connects as this NON-superuser role so row-level security actually
# applies — the bootstrap user is a superuser and superusers bypass RLS.
set -e

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    CREATE ROLE harmony_app LOGIN PASSWORD '${PG_APP_PASSWORD:-harmony_app_dev}';
    GRANT USAGE ON SCHEMA public TO harmony_app;
EOSQL
