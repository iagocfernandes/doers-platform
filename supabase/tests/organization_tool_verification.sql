begin;
insert into auth.users(id) values ('f0000000-0000-0000-0000-000000000001');
insert into public.organizations(id, name, slug) values
  ('f1000000-0000-0000-0000-000000000001', 'Tools', 'tools-verification'),
  ('f1000000-0000-0000-0000-000000000002', 'Other', 'tools-other');
insert into public.memberships(organization_id, user_id, role) values
  ('f1000000-0000-0000-0000-000000000001', 'f0000000-0000-0000-0000-000000000001', 'owner');
insert into public.agents(id, organization_id, name) values
  ('f3000000-0000-0000-0000-000000000001', 'f1000000-0000-0000-0000-000000000001', 'Steve'),
  ('f3000000-0000-0000-0000-000000000002', 'f1000000-0000-0000-0000-000000000002', 'Other');

set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"f0000000-0000-0000-0000-000000000001"}', true);
select public.set_organization_tool_preference('f1000000-0000-0000-0000-000000000001',
  'communication', 'slack', null, 'f2000000-0000-0000-0000-000000000001');
select set_config('doers_test.revision', (select updated_at::text from public.organization_tool_preferences), true);

do $$
begin
  assert not has_function_privilege(current_user,
    'public.record_organization_tool_verification(uuid,uuid,uuid,text,text,text,timestamptz,uuid,jsonb,text,timestamptz)', 'EXECUTE');
  assert not has_table_privilege('doers_tool_verifier', 'public.organization_tool_preferences', 'UPDATE');
  assert not has_table_privilege('doers_tool_verifier', 'public.memberships', 'SELECT');
end $$;

set local role doers_tool_verifier;
do $$
declare
  org_id constant uuid := 'f1000000-0000-0000-0000-000000000001';
  actor_id constant uuid := 'f0000000-0000-0000-0000-000000000001';
  agent_id constant uuid := 'f3000000-0000-0000-0000-000000000001';
  key constant uuid := 'f2000000-0000-0000-0000-000000000002';
  ref constant text := 'f4000000-0000-0000-0000-000000000001';
  revision constant timestamptz := current_setting('doers_test.revision')::timestamptz;
  config constant jsonb := '{"destination_id":"C123", "team_id":"T123"}';
  result jsonb;
begin
  assert public.record_organization_tool_verification(org_id, actor_id, agent_id, 'sales',
    'communication', 'slack', revision, key, config, null, null) is null;
  begin
    perform public.record_organization_tool_verification(org_id, actor_id, agent_id, 'default',
      'communication', 'slack', revision, key, config, null, null);
    raise exception 'Reused a pending verification key with another profile';
  exception when serialization_failure then null;
  end;
  begin
    perform public.record_organization_tool_verification(org_id, actor_id,
      'f3000000-0000-0000-0000-000000000002', 'sales', 'communication', 'slack', revision, key, config, null, null);
    raise exception 'Verified an agent in another organization';
  exception when insufficient_privilege then null;
  end;
  begin
    perform public.record_organization_tool_verification(org_id, actor_id, agent_id, 'sales',
      'communication', 'slack', revision, key, config || '{"token":"fake"}', null, null);
    raise exception 'Accepted a secret-shaped configuration';
  exception when invalid_parameter_value then null;
  end;
  begin
    perform public.record_organization_tool_verification(org_id, actor_id, agent_id, 'sales',
      'communication', 'slack', revision, key, config, ref, 'infinity');
    raise exception 'Accepted an infinite verification date';
  exception when invalid_parameter_value then null;
  end;
  begin
    perform public.record_organization_tool_verification(org_id, actor_id, agent_id, 'sales',
      'communication', 'slack', revision, key, config, 'raw-reference', now());
    raise exception 'Accepted a non-opaque connection reference';
  exception when check_violation then null;
  end;
  result := public.record_organization_tool_verification(org_id, actor_id, agent_id, 'sales',
    'communication', 'slack', revision, key, config, ref, now());
  assert result->'config' = config and result->>'connection_ref' = ref and result->>'verified_at' is not null;
  assert result = public.record_organization_tool_verification(org_id, actor_id, agent_id, 'sales',
    'communication', 'slack', revision, key, config, null, null);
  begin
    perform public.record_organization_tool_verification(org_id, actor_id, agent_id, 'default',
      'communication', 'slack', revision, key, config, null, null);
    raise exception 'Replayed the proof with another profile';
  exception when serialization_failure then null;
  end;
  begin
    perform public.record_organization_tool_verification(org_id, actor_id, agent_id, 'sales',
      'communication', 'slack', revision, 'f2000000-0000-0000-0000-000000000003', config, null, null);
    raise exception 'Accepted a stale revision';
  exception when serialization_failure then null;
  end;
end $$;

reset role;
do $$
begin
  assert exists (select 1 from doers_private.organization_tool_verification_receipts
    where profile_id = 'sales' and agent_id = 'f3000000-0000-0000-0000-000000000001');
end $$;

set local role doers_tool_runtime;
select set_config('request.jwt.claims',
  '{"organization_id":"f1000000-0000-0000-0000-000000000001","agent_id":"f3000000-0000-0000-0000-000000000001"}', true);
do $$
declare
  org_id constant uuid := 'f1000000-0000-0000-0000-000000000001';
  actor_id constant uuid := 'f0000000-0000-0000-0000-000000000001';
  agent_id constant uuid := 'f3000000-0000-0000-0000-000000000001';
  scope jsonb;
begin
  scope := public.resolve_organization_tool_runtime(org_id, agent_id, actor_id);
  assert scope->>'role' = 'owner';
  assert scope->'preferences'->0->>'provider' = 'slack';
  assert public.resolve_organization_tool_runtime(org_id, 'f3000000-0000-0000-0000-000000000002', actor_id) is null;
  assert not has_function_privilege(current_user,
    'public.record_organization_tool_verification(uuid,uuid,uuid,text,text,text,timestamptz,uuid,jsonb,text,timestamptz)', 'EXECUTE');
  assert not has_table_privilege(current_user, 'public.organization_tool_preferences', 'SELECT');
end $$;
reset role;
do $$
declare
  teams_config constant jsonb := '{"team_id":"f3000000-0000-0000-0000-000000000001",
    "destination_id":"19:skypespaces_example@thread.skype"}';
begin
  -- Exercise the table constraint that protects stored, verified preferences.
  update public.organization_tool_preferences set provider = 'microsoft_teams', config = teams_config
  where organization_id = 'f1000000-0000-0000-0000-000000000001' and kind = 'communication';
  assert found;
  assert doers_private.valid_tool_destination('microsoft_teams',
    teams_config || '{"destination_id":"19:example@thread.tacv2"}');
  assert not doers_private.valid_tool_destination('microsoft_teams',
    teams_config || '{"destination_id":"19:example@thread.unrecognized"}');
  assert doers_private.valid_tool_destination('clickup', '{"destination_id":"44"}');
  assert doers_private.valid_tool_destination('clickup',
    '{"destination_id":"44","assignee_id":"81","status_map":{"todo":"Backlog","completed":"Feito"}}');
  assert not doers_private.valid_tool_destination('clickup',
    '{"destination_id":"44","assignee_id":81,"status_map":{"todo":"Backlog"}}');
  assert not doers_private.valid_tool_destination('clickup',
    '{"destination_id":"44","status_map":{"token":"Backlog"}}');
  assert not doers_private.valid_tool_destination('clickup',
    '{"destination_id":"44","status_map":{"todo":" "}}');
  assert not doers_private.valid_tool_destination('clickup',
    '{"destination_id":"44","status_map":{"todo":["Backlog"]}}');
  assert not doers_private.valid_tool_destination('microsoft_teams', teams_config || '{"assignee_id":"81"}');
end $$;
update public.memberships set status = 'revoked'
  where organization_id = 'f1000000-0000-0000-0000-000000000001'
    and user_id = 'f0000000-0000-0000-0000-000000000001';
set local role doers_tool_runtime;
do $$
begin
  assert public.resolve_organization_tool_runtime('f1000000-0000-0000-0000-000000000001',
    'f3000000-0000-0000-0000-000000000001', 'f0000000-0000-0000-0000-000000000001') is null;
end $$;

rollback;
