-- TradeFair per-service database roles (Postgres).
--
-- Run ONCE by a superuser against the target database, after `alembic upgrade
-- head` has created the five schemas:
--
--     psql "$DATABASE_URL" -v ON_ERROR_STOP=1 \
--       -v svc_auth_password="$SVC_AUTH_PASSWORD" \
--       -v svc_market_password="$SVC_MARKET_PASSWORD" \
--       -v svc_biz_password="$SVC_BIZ_PASSWORD" \
--       -v svc_comm_password="$SVC_COMM_PASSWORD" \
--       -v svc_analytics_password="$SVC_ANALYTICS_PASSWORD" \
--       -f deploy/infra/init_roles.sql
--
-- Roles are cluster-scoped and CREATE ROLE is not transactional, so this lives
-- in an operator-run script instead of an Alembic revision.
--
-- !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
-- !! NEVER PUT REAL PASSWORDS IN THIS FILE. They arrive from a secret      !!
-- !! manager through the -v flags above (or a templating step that renders  !!
-- !! them at apply time). Nothing here is committed with credentials in it.!!
-- !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
--
-- Why the passwords go through a session setting instead of being written into
-- the DO bodies: psql does NOT substitute :variables inside dollar-quoted
-- blocks, so a literal ':password' inside DO $$ ... $$ would silently create
-- every role with the password ":password". Passing it through a custom GUC
-- keeps the value out of the script and out of the DO body.
--
-- Each role gets its own schema and a locked-down search_path, so a leaked
-- credential reaches one service's tables only.

-- auth --------------------------------------------------------------------
SET tf.svc_password = :'svc_auth_password';
DO $$
DECLARE
  pw text := current_setting('tf.svc_password', true);
BEGIN
  IF pw IS NULL OR pw = '' THEN
    RAISE EXCEPTION 'tf.svc_password is empty; pass -v svc_auth_password=... (see deploy/infra/README.md)';
  END IF;
  EXECUTE format('CREATE ROLE svc_auth LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', pw);
EXCEPTION
  WHEN duplicate_object THEN RAISE NOTICE 'role svc_auth already exists, skipping';
END $$;
RESET tf.svc_password;
GRANT USAGE, CREATE ON SCHEMA auth TO svc_auth;
ALTER ROLE svc_auth SET search_path TO auth;

-- marketplace -------------------------------------------------------------
SET tf.svc_password = :'svc_market_password';
DO $$
DECLARE
  pw text := current_setting('tf.svc_password', true);
BEGIN
  IF pw IS NULL OR pw = '' THEN
    RAISE EXCEPTION 'tf.svc_password is empty; pass -v svc_market_password=... (see deploy/infra/README.md)';
  END IF;
  EXECUTE format('CREATE ROLE svc_market LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', pw);
EXCEPTION
  WHEN duplicate_object THEN RAISE NOTICE 'role svc_market already exists, skipping';
END $$;
RESET tf.svc_password;
GRANT USAGE, CREATE ON SCHEMA market TO svc_market;
ALTER ROLE svc_market SET search_path TO market;

-- businesses --------------------------------------------------------------
SET tf.svc_password = :'svc_biz_password';
DO $$
DECLARE
  pw text := current_setting('tf.svc_password', true);
BEGIN
  IF pw IS NULL OR pw = '' THEN
    RAISE EXCEPTION 'tf.svc_password is empty; pass -v svc_biz_password=... (see deploy/infra/README.md)';
  END IF;
  EXECUTE format('CREATE ROLE svc_biz LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', pw);
EXCEPTION
  WHEN duplicate_object THEN RAISE NOTICE 'role svc_biz already exists, skipping';
END $$;
RESET tf.svc_password;
GRANT USAGE, CREATE ON SCHEMA biz TO svc_biz;
ALTER ROLE svc_biz SET search_path TO biz;

-- communication -----------------------------------------------------------
SET tf.svc_password = :'svc_comm_password';
DO $$
DECLARE
  pw text := current_setting('tf.svc_password', true);
BEGIN
  IF pw IS NULL OR pw = '' THEN
    RAISE EXCEPTION 'tf.svc_password is empty; pass -v svc_comm_password=... (see deploy/infra/README.md)';
  END IF;
  EXECUTE format('CREATE ROLE svc_comm LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', pw);
EXCEPTION
  WHEN duplicate_object THEN RAISE NOTICE 'role svc_comm already exists, skipping';
END $$;
RESET tf.svc_password;
GRANT USAGE, CREATE ON SCHEMA comm TO svc_comm;
ALTER ROLE svc_comm SET search_path TO comm;

-- analytics ---------------------------------------------------------------
SET tf.svc_password = :'svc_analytics_password';
DO $$
DECLARE
  pw text := current_setting('tf.svc_password', true);
BEGIN
  IF pw IS NULL OR pw = '' THEN
    RAISE EXCEPTION 'tf.svc_password is empty; pass -v svc_analytics_password=... (see deploy/infra/README.md)';
  END IF;
  EXECUTE format('CREATE ROLE svc_analytics LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', pw);
EXCEPTION
  WHEN duplicate_object THEN RAISE NOTICE 'role svc_analytics already exists, skipping';
END $$;
RESET tf.svc_password;
GRANT USAGE, CREATE ON SCHEMA analytics TO svc_analytics;
ALTER ROLE svc_analytics SET search_path TO analytics;
