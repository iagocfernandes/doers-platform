begin;
insert into auth.users(id) values
  ('d0000000-0000-0000-0000-000000000001'), ('d0000000-0000-0000-0000-000000000002');
insert into public.organizations(id, name, slug) values
  ('d1000000-0000-0000-0000-000000000001', 'Agent tools', 'agent-tools-test');
insert into public.memberships(organization_id, user_id, role) values
  ('d1000000-0000-0000-0000-000000000001', 'd0000000-0000-0000-0000-000000000001', 'owner'),
  ('d1000000-0000-0000-0000-000000000001', 'd0000000-0000-0000-0000-000000000002', 'operator');
insert into public.agents(id, organization_id, name) values
  ('d3000000-0000-0000-0000-000000000001', 'd1000000-0000-0000-0000-000000000001', 'Sales'),
  ('d3000000-0000-0000-0000-000000000002', 'd1000000-0000-0000-0000-000000000001', 'Other');

set local role doers_tool_runtime;
select set_config('request.jwt.claims',
  '{"role":"doers_tool_runtime","organization_id":"d1000000-0000-0000-0000-000000000001","agent_id":"d3000000-0000-0000-0000-000000000001"}', true);
do $$
declare
  org constant uuid := 'd1000000-0000-0000-0000-000000000001';
  actor constant uuid := 'd0000000-0000-0000-0000-000000000001';
  agent constant uuid := 'd3000000-0000-0000-0000-000000000001';
  key constant uuid := 'd2000000-0000-0000-0000-000000000001';
  verification_key constant uuid := 'd2000000-0000-0000-0000-000000000002';
  chosen jsonb;
  verified jsonb;
  revision timestamptz;
begin
  chosen := public.set_organization_tool_runtime_preference(org, agent, 'sales', actor,
    'communication', 'slack', null, key);
  assert chosen->>'provider' = 'slack' and chosen->>'updated_by' = actor::text;
  assert chosen = public.set_organization_tool_runtime_preference(org, agent, 'sales', actor,
    'communication', 'slack', null, key);
  revision := (chosen->>'updated_at')::timestamptz;
  perform set_config('doers_agent_test.revision', revision::text, true);
  begin
    perform public.set_organization_tool_runtime_preference(org, agent, 'sales', actor,
      'communication', 'doers', revision, key);
    raise exception 'Accepted idempotency collision';
  exception when serialization_failure then null; end;
  begin
    perform public.set_organization_tool_runtime_preference(org, agent, 'default', actor,
      'communication', 'slack', null, key);
    raise exception 'Replayed another profile receipt';
  exception when serialization_failure then null; end;
  begin
    perform public.set_organization_tool_runtime_preference(org, agent, 'sales',
      'd0000000-0000-0000-0000-000000000002', 'tasks', 'doers', null, key);
    raise exception 'Operator changed preference';
  exception when insufficient_privilege then null; end;
  begin
    perform public.set_organization_tool_runtime_preference(org,
      'd3000000-0000-0000-0000-000000000002', 'sales', actor, 'tasks', 'doers', null, key);
    raise exception 'Escaped JWT binding';
  exception when insufficient_privilege then null; end;
  begin
    perform public.set_organization_tool_runtime_preference(org, agent, '', actor, 'tasks', 'doers', null, key);
    raise exception 'Accepted missing profile';
  exception when insufficient_privilege then null; end;
  assert public.record_organization_tool_runtime_verification(org, actor, agent, 'sales',
    'communication', 'slack', revision, verification_key,
    '{"destination_id":"C123", "team_id":"T123"}', null, null) is null;
  verified := public.record_organization_tool_runtime_verification(org, actor, agent, 'sales',
    'communication', 'slack', revision, verification_key,
    '{"destination_id":"C123", "team_id":"T123"}', 'd4000000-0000-0000-0000-000000000001', now());
  assert verified->>'verified_at' is not null;
  assert verified = public.record_organization_tool_runtime_verification(org, actor, agent, 'sales',
    'communication', 'slack', revision, verification_key,
    '{"destination_id":"C123", "team_id":"T123"}', null, null);
  begin
    perform public.record_organization_tool_runtime_verification(org, actor,
      'd3000000-0000-0000-0000-000000000002', 'sales', 'communication', 'slack', revision,
      verification_key, '{"destination_id":"C123", "team_id":"T123"}', null, null);
    raise exception 'Verification escaped JWT binding';
  exception when insufficient_privilege then null; end;
  assert not has_table_privilege(current_user, 'public.organization_tool_preferences', 'UPDATE');
  assert not has_table_privilege(current_user, 'doers_private.organization_tool_runtime_receipts', 'SELECT');
  assert not has_function_privilege('authenticated',
    'public.set_organization_tool_runtime_preference(uuid,uuid,text,uuid,text,text,timestamptz,uuid)', 'EXECUTE');
  assert not has_function_privilege('authenticated',
    'public.record_organization_tool_runtime_verification(uuid,uuid,uuid,text,text,text,timestamptz,uuid,jsonb,text,timestamptz)', 'EXECUTE');
end $$;

reset role;
do $$ begin
  assert exists (select 1 from doers_private.organization_tool_runtime_receipts
    where organization_id = 'd1000000-0000-0000-0000-000000000001'
      and actor_id = 'd0000000-0000-0000-0000-000000000001'
      and agent_id = 'd3000000-0000-0000-0000-000000000001' and profile_id = 'sales');
end $$;
update public.memberships set status = 'revoked'
  where user_id = 'd0000000-0000-0000-0000-000000000001';
set local role doers_tool_runtime;
do $$ begin
  begin
    perform public.set_organization_tool_runtime_preference(
      'd1000000-0000-0000-0000-000000000001', 'd3000000-0000-0000-0000-000000000001', 'sales',
      'd0000000-0000-0000-0000-000000000001', 'communication', 'slack', null,
      'd2000000-0000-0000-0000-000000000001');
    raise exception 'Revoked owner replayed mutation';
  exception when insufficient_privilege then null; end;
end $$;
rollback;
