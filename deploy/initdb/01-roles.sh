#!/bin/sh
# Runs once when the Postgres volume is created (official postgres image).
# Two roles, as in production: the owner runs migrations, the app role is what the API
# and the worker use. The app role is not the owner and cannot bypass row-level security.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<SQL
CREATE ROLE vereins_owner LOGIN PASSWORD '${VEREINS_OWNER_PASSWORD}';
CREATE ROLE vereins_app LOGIN PASSWORD '${VEREINS_APP_PASSWORD}' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE vereins OWNER vereins_owner;
SQL
