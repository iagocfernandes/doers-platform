-- Isolated database only, after migrations. Rolls all fixtures back.
begin;

insert into auth.users(id) values
  ('f0000000-0000-0000-0000-000000000001'),
  ('f0000000-0000-0000-0000-000000000002'),
  ('f0000000-0000-0000-0000-000000000003'),
  ('f0000000-0000-0000-0000-000000000004');
insert into public.organizations(id, name, slug) values
  ('f1000000-0000-0000-0000-000000000001', 'First', 'tool-preferences-test-a'),
  ('f1000000-0000-0000-0000-000000000002', 'Second', 'tool-preferences-test-b');
insert into public.memberships(organization_id, user_id, role) values
  ('f1000000-0000-0000-0000-000000000001', 'f0000000-0000-0000-0000-000000000001', 'owner'),
  ('f1000000-0000-0000-0000-000000000002', 'f0000000-0000-0000-0000-000000000001', 'owner'),
  ('f1000000-0000-0000-0000-000000000001', 'f0000000-0000-0000-0000-000000000002', 'owner'),
  ('f1000000-0000-0000-0000-000000000001', 'f0000000-0000-0000-0000-000000000003', 'operator'),
  ('f1000000-0000-0000-0000-000000000001', 'f0000000-0000-0000-0000-000000000004', 'viewer');
select set_config('request.jwt.claim.sub', '', true);

set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"f0000000-0000-0000-0000-000000000001"}', true);
do $$
declare
  org_a constant uuid := 'f1000000-0000-0000-0000-000000000001';
  org_b constant uuid := 'f1000000-0000-0000-0000-000000000002';
  key_a constant uuid := 'f2000000-0000-0000-0000-000000000001';
  key_b constant uuid := 'f2000000-0000-0000-0000-000000000002';
  original jsonb;
  revision timestamptz;
begin
  if exists (select 1 from public.organization_tool_preferences where organization_id = org_a) then
    raise exception 'Expected no stored default preference';
  end if;

  original := public.set_organization_tool_preference(org_a, 'tasks', 'notion', null, key_a);
  if original->>'organization_id' is distinct from org_a::text
    or original->>'kind' is distinct from 'tasks' or original->>'provider' is distinct from 'notion'
    or original->>'updated_by' is distinct from auth.uid()::text or original->>'updated_at' is null
    or original->'config' is distinct from '{}'::jsonb
    or original->'connection_ref' is distinct from 'null'::jsonb
    or original->'verified_at' is distinct from 'null'::jsonb then
    raise exception 'Unexpected first preference: %', original;
  end if;
  if public.set_organization_tool_preference(org_a, 'tasks', 'notion', null, key_a) is distinct from original then
    raise exception 'Retry did not return the original response';
  end if;
  if public.set_organization_tool_preference(org_b, 'communication', 'slack', null, key_a)->>'provider'
    is distinct from 'slack' then
    raise exception 'Idempotency key leaked across organizations';
  end if;

  begin
    perform public.set_organization_tool_preference(org_a, 'communication', 'slack', null, key_a);
    raise exception 'Accepted reused key for another preference kind';
  exception when serialization_failure then null;
  end;
  begin
    perform public.set_organization_tool_preference(org_a, 'tasks', 'clickup', null, key_b);
    raise exception 'Accepted null revision with existing preference';
  exception when serialization_failure then null;
  end;
  begin
    perform public.set_organization_tool_preference(org_a, 'tasks', 'notion', '2000-01-01', key_b);
    raise exception 'Accepted stale revision for a no-op';
  exception when serialization_failure then null;
  end;
  begin
    perform public.set_organization_tool_preference(org_a, 'communication', 'notion', null, key_b);
    raise exception 'Accepted a provider for the wrong kind';
  exception when invalid_parameter_value then null;
  end;

  revision := (original->>'updated_at')::timestamptz;
  if public.set_organization_tool_preference(org_a, 'tasks', 'clickup', revision, key_b)->>'provider'
    is distinct from 'clickup' then
    raise exception 'Conditional update failed';
  end if;
  if public.set_organization_tool_preference(org_a, 'tasks', 'notion', null, key_a) is distinct from original then
    raise exception 'Retry returned current preference instead of its stored response';
  end if;

  if has_table_privilege(current_user, 'public.organization_tool_preferences', 'INSERT')
    or has_table_privilege(current_user, 'public.organization_tool_preferences', 'UPDATE')
    or has_table_privilege(current_user, 'public.organization_tool_preferences', 'DELETE')
    or has_table_privilege(current_user, 'public.organization_tool_preferences', 'TRUNCATE') then
    raise exception 'User has direct table write privileges';
  end if;
  begin
    perform 1 from doers_private.organization_tool_preference_receipts;
    raise exception 'Owner can read private receipts';
  exception when insufficient_privilege then null;
  end;
end $$;

reset role;
-- Fixture for a preference populated by a future trusted verification path.
update public.organization_tool_preferences
set config = '{"destination_id":"123"}', connection_ref = 'f4000000-0000-0000-0000-000000000002', verified_at = updated_at
where organization_id = 'f1000000-0000-0000-0000-000000000001' and kind = 'tasks';

set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"f0000000-0000-0000-0000-000000000002"}', true);
do $$
declare
  org_a constant uuid := 'f1000000-0000-0000-0000-000000000001';
  org_b constant uuid := 'f1000000-0000-0000-0000-000000000002';
  key_a constant uuid := 'f2000000-0000-0000-0000-000000000001';
  key_b constant uuid := 'f2000000-0000-0000-0000-000000000002';
  saved public.organization_tool_preferences%rowtype;
  result jsonb;
begin
  select * into strict saved from public.organization_tool_preferences where organization_id = org_a;
  result := public.set_organization_tool_preference(org_a, 'tasks', 'clickup', saved.updated_at, key_a);
  if result is distinct from to_jsonb(saved) then
    raise exception 'Same-provider selection changed configuration or actor key collided';
  end if;
  result := public.set_organization_tool_preference(org_a, 'tasks', 'doers', saved.updated_at, key_b);
  if result->>'provider' is distinct from 'doers' or result->>'updated_by' is distinct from auth.uid()::text
    or result->'config' is distinct from '{}'::jsonb or result->'connection_ref' is distinct from 'null'::jsonb
    or result->'verified_at' is distinct from 'null'::jsonb
    or not coalesce((result->>'updated_at')::timestamptz > saved.updated_at, false) then
    raise exception 'Provider switch did not reset configuration and advance revision';
  end if;
  begin
    perform public.set_organization_tool_preference(org_b, 'tasks', 'doers', null, key_a);
    raise exception 'Owner changed a different organization';
  exception when insufficient_privilege then null;
  end;
end $$;

do $$
declare
  org_a constant uuid := 'f1000000-0000-0000-0000-000000000001';
  org_b constant uuid := 'f1000000-0000-0000-0000-000000000002';
  key_a constant uuid := 'f2000000-0000-0000-0000-000000000001';
  user_id uuid;
begin
  foreach user_id in array array[
    'f0000000-0000-0000-0000-000000000003'::uuid,
    'f0000000-0000-0000-0000-000000000004'::uuid
  ] loop
    perform set_config('request.jwt.claims', jsonb_build_object('sub', user_id, 'user_metadata', jsonb_build_object('role', 'owner'))::text, true);
    if not exists (select 1 from public.organization_tool_preferences where organization_id = org_a)
      or exists (select 1 from public.organization_tool_preferences where organization_id = org_b) then
      raise exception 'Incorrect member read scope for %', user_id;
    end if;
    begin
      perform public.set_organization_tool_preference(org_a, 'communication', 'slack', null, key_a);
      raise exception 'Non-owner can change preferences';
    exception when insufficient_privilege then null;
    end;
  end loop;
end $$;

set local role anon;
do $$
begin
  if has_function_privilege(current_user,
    'public.set_organization_tool_preference(uuid,text,text,timestamptz,uuid)', 'EXECUTE') then
    raise exception 'Unauthenticated role has RPC execute privilege';
  end if;
  begin
    perform 1 from public.organization_tool_preferences;
    raise exception 'Unauthenticated user can read preferences';
  exception when insufficient_privilege then null;
  end;
  begin
    perform public.set_organization_tool_preference(null, 'tasks', 'notion', null, null);
    raise exception 'Unauthenticated user can execute the RPC';
  exception when insufficient_privilege then null;
  end;
end $$;

set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"f0000000-0000-0000-0000-000000000001","is_anonymous":true}', true);
do $$
begin
  if exists (select 1 from public.organization_tool_preferences) then
    raise exception 'Anonymous Auth session can read preferences';
  end if;
  begin
    perform public.set_organization_tool_preference('f1000000-0000-0000-0000-000000000001',
      'tasks', 'notion', null, 'f2000000-0000-0000-0000-000000000001');
    raise exception 'Anonymous Auth session can replay an owner receipt';
  exception when insufficient_privilege then null;
  end;
end $$;

reset role;
update public.memberships set status = 'revoked'
where organization_id = 'f1000000-0000-0000-0000-000000000001'
  and user_id = 'f0000000-0000-0000-0000-000000000001';
set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"f0000000-0000-0000-0000-000000000001"}', true);
do $$
declare
  org_a constant uuid := 'f1000000-0000-0000-0000-000000000001';
begin
  if exists (select 1 from public.organization_tool_preferences where organization_id = org_a) then
    raise exception 'Revoked owner can read preferences';
  end if;
  begin
    perform public.set_organization_tool_preference(org_a, 'tasks', 'notion', null, 'f2000000-0000-0000-0000-000000000001');
    raise exception 'Revoked owner can replay a receipt';
  exception when insufficient_privilege then null;
  end;
end $$;

reset role;
do $$
declare
  org_a constant uuid := 'f1000000-0000-0000-0000-000000000001';
begin
  if (select count(*) from doers_private.organization_tool_preference_receipts where organization_id = org_a) <> 4 then
    raise exception 'Retries or failures changed the audit count';
  end if;
  if not exists (
    select 1 from doers_private.organization_tool_preference_receipts
    where organization_id = org_a and actor_id = 'f0000000-0000-0000-0000-000000000002'
      and kind = 'tasks' and previous_provider = 'clickup' and provider = 'doers'
      and expected_updated_at is not null and response->>'provider' = 'doers'
  ) then
    raise exception 'Provider switch missing from audit';
  end if;
end $$;

rollback;
