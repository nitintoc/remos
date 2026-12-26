-- M2 step 3: tool versions, tests and the switch (section 9.4).

-- Built-in tools are code in the product, found by a fixed key, never by their name.
alter table tools add column builtin_key text;
alter table tools add constraint tools_builtin_key check ((origin = 'builtin') = (builtin_key is not null));

-- What the person said each output should be. A confirmed test must have passed.
alter table tool_tests add column expected jsonb not null default '{}';
alter table tool_tests add constraint tool_tests_confirmed_passed check (confirmed_by is null or passed);

-- Whether an actor is a person (rule 13). Runs with the caller's rights, so it sees only the
-- caller's shop.
create function is_person_actor(p_actor uuid) returns boolean language sql stable as $$
  select exists (select 1 from actors where id = p_actor and type = 'person')
$$;
grant execute on function is_person_actor(uuid) to rem_app;

-- A tool version is switched on only with a passed test that a person confirmed (rule 13: not an
-- agent or the system). Enforced here as well as in the application.
create function active_tool_tested() returns trigger language plpgsql as $$
begin
  if new.subject = 'tool' and not exists (
    select 1
    from tools t
    join tool_tests tt on tt.org_id = t.org_id and tt.tool_id = t.id
    where t.org_id = new.org_id and t.lineage_id = new.lineage_id and t.version = new.version
      and tt.passed and is_person_actor(tt.confirmed_by)
  ) then
    raise exception 'tool version has no confirmed test' using errcode = '23514';
  end if;
  return new;
end $$;
create trigger active_tool_tested before insert or update on active_versions
  for each row execute function active_tool_tested();
