-- Creates the roles from section 5.3 and the remfoundry database. Run as a superuser with psql.
-- Used by the dev compose file (init-roles.sh), the Windows dev setup and the product image.
--   rem_migrator  owns the schema and runs migrations
--   rem_app       the application: no ownership, cannot bypass row-level security
--   rem_auth      cannot log in; owns only the login functions (auth_*), which need to
--                 find a user's sessions and shops before the shop is known
-- Passwords come from the environment, never from the command line or this file.
-- Safe to run again: existing roles get the passwords from the environment.
\set ON_ERROR_STOP on
\getenv migrator_pw REM_MIGRATOR_PASSWORD
\getenv app_pw REM_APP_PASSWORD
\if :{?migrator_pw}
\else
  do $$ begin raise exception 'REM_MIGRATOR_PASSWORD is not set'; end $$;
\endif
\if :{?app_pw}
\else
  do $$ begin raise exception 'REM_APP_PASSWORD is not set'; end $$;
\endif

select 'create role rem_migrator login' where not exists (select from pg_roles where rolname = 'rem_migrator') \gexec
select 'create role rem_app login' where not exists (select from pg_roles where rolname = 'rem_app') \gexec
select 'create role rem_auth nologin' where not exists (select from pg_roles where rolname = 'rem_auth') \gexec

-- the test suite creates throwaway databases as rem_migrator, hence createdb
alter role rem_migrator login password :'migrator_pw' nosuperuser createdb nocreaterole nobypassrls;
alter role rem_app login password :'app_pw' nosuperuser nocreatedb nocreaterole nobypassrls;
alter role rem_auth nologin nosuperuser nocreatedb nocreaterole bypassrls;
grant rem_auth to rem_migrator;   -- lets migrations hand the auth_ functions to rem_auth

select 'create database remfoundry owner rem_migrator'
  where not exists (select from pg_database where datname = 'remfoundry') \gexec
\connect remfoundry
revoke all on database remfoundry from public;
grant connect on database remfoundry to rem_app;
revoke create on schema public from public;
alter schema public owner to rem_migrator;
grant usage on schema public to rem_app, rem_auth;
