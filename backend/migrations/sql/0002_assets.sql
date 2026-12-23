-- M1: assets and shop record. Runs as rem_migrator.
-- Wages (rule 9): the application role loses all direct access. Owners read and add wages only
-- through two functions that check, inside the database, that the signed-in person (app.user_id,
-- set per transaction like app.org_id) is an owner of the current shop. Every read is logged.

revoke all on wages from rem_app;

-- added: one row each time an owner shows wages (section 11.4, "each viewing is logged")
create table wage_views (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  actor_id uuid not null,
  viewed_at timestamptz not null default now(),
  foreign key (org_id, actor_id) references actors (org_id, id)
);
create index wage_views_recent on wage_views (org_id, viewed_at desc);
alter table wage_views enable row level security;
alter table wage_views force row level security;
create policy same_org on wage_views
  using (org_id = app_org_id()) with check (org_id = app_org_id());
grant select, insert on wage_views to rem_app;   -- append-only like other history

-- The person actor of the signed-in user, if that user is an owner of the current shop.
-- Runs as the caller (no security definer): row-level security still applies.
create function app_owner_actor() returns uuid language sql stable as $$
  select a.id from actors a
  join memberships m on m.org_id = a.org_id and m.user_id = a.user_id
  where a.type = 'person' and a.user_id = app_user_id() and a.org_id = app_org_id()
    and m.role = 'owner'
  limit 1
$$;

-- These run as the table owner (rem_migrator). Row-level security is forced, so they still see
-- only the current shop. search_path is fixed so callers cannot substitute objects.
create function wages_for_owner()
returns table (id uuid, person_lineage_id uuid, amount_per_hour numeric(10,2), valid_from date)
language plpgsql security definer set search_path = public, pg_temp as $$
declare viewer uuid := app_owner_actor();
begin
  if viewer is null then
    raise exception 'only owners can see wages' using errcode = '42501';
  end if;
  insert into wage_views (org_id, actor_id) values (app_org_id(), viewer);
  return query
    select w.id, w.person_lineage_id, w.amount_per_hour, w.valid_from from wages w
    order by w.person_lineage_id, w.valid_from desc;
end $$;

create function wages_add(p_person_lineage_id uuid, p_amount numeric, p_valid_from date)
returns wages language plpgsql security definer set search_path = public, pg_temp as $$
declare result wages;
begin
  if app_owner_actor() is null then
    raise exception 'only owners can change wages' using errcode = '42501';
  end if;
  insert into wages (org_id, person_lineage_id, amount_per_hour, valid_from)
  values (app_org_id(), p_person_lineage_id, p_amount, p_valid_from)
  returning * into result;
  return result;
end $$;

revoke all on function wages_for_owner(), wages_add(uuid, numeric, date), app_owner_actor() from public;
grant execute on function wages_for_owner(), wages_add(uuid, numeric, date), app_owner_actor() to rem_app;
