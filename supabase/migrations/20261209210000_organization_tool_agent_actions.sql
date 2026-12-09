begin;

-- Restricted Office credentials can configure tools only inside their binding.
-- The caller's actor is independently checked against current owner membership.
create function doers_private.assert_tool_runtime_scope(
  p_organization_id uuid, p_agent_id uuid, p_profile_id text
) returns void language plpgsql security invoker set search_path = ''
as $function$
begin
  if auth.jwt()->>'role' is distinct from 'doers_tool_runtime'
    or auth.jwt()->>'organization_id' is distinct from p_organization_id::text
    or auth.jwt()->>'agent_id' is distinct from p_agent_id::text
    or coalesce(p_profile_id !~ '^[a-z0-9][a-z0-9_-]{0,63}$', true) then
    raise exception 'Tool runtime binding required' using errcode = '42501';
  end if;
end;
$function$;
revoke all on function doers_private.assert_tool_runtime_scope(uuid, uuid, text) from public, anon, authenticated;

create table doers_private.organization_tool_runtime_receipts (
  organization_id uuid not null references public.organizations(id) on delete cascade,
  actor_id uuid not null, agent_id uuid not null, profile_id text not null,
  idempotency_key uuid not null, kind text not null, provider text not null,
  expected_updated_at timestamptz, previous_provider text, response jsonb not null,
  created_at timestamptz not null default clock_timestamp(),
  primary key (organization_id, actor_id, agent_id, profile_id, idempotency_key)
);
alter table doers_private.organization_tool_runtime_receipts enable row level security;
alter table doers_private.organization_tool_runtime_receipts force row level security;
revoke all on doers_private.organization_tool_runtime_receipts from public, anon, authenticated, doers_tool_runtime;

create function doers_private.set_organization_tool_runtime_preference(
  p_organization_id uuid,
  p_agent_id uuid, p_profile_id text, p_actor_id uuid,
  p_kind text,
  p_provider text,
  p_expected_updated_at timestamptz,
  p_idempotency_key uuid
) returns jsonb
language plpgsql security definer set search_path = ''
as $function$
declare
  request_actor_id uuid := p_actor_id;
  preference public.organization_tool_preferences%rowtype;
  receipt doers_private.organization_tool_runtime_receipts%rowtype;
  previous_provider text;
  result jsonb;
begin
  perform doers_private.assert_tool_runtime_scope(p_organization_id, p_agent_id, p_profile_id);
  if request_actor_id is null or (auth.jwt()->>'is_anonymous') = 'true' then
    raise exception 'Active organization owner required' using errcode = '42501';
  end if;

  -- Serialize writes across kinds, including first inserts and receipt keys.
  -- Hold the membership lock until commit so a concurrent revocation cannot race the write.
  perform 1
  from public.organizations o
  join public.memberships m on m.organization_id = o.id
  join public.agents a on a.organization_id = o.id
  where o.id = p_organization_id and m.user_id = request_actor_id
    and m.role = 'owner' and m.status = 'active'
    and a.id = p_agent_id and a.status = 'active'
  for no key update of o for share of m, a;
  if not found then
    raise exception 'Active organization owner required' using errcode = '42501';
  end if;

  if p_idempotency_key is null or (case p_kind
    when 'tasks' then p_provider in ('doers', 'notion', 'clickup')
    when 'communication' then p_provider in ('doers', 'slack', 'microsoft_teams')
    else false
  end) is distinct from true then
    raise exception 'Invalid tool preference request' using errcode = '22023';
  end if;

  select r.* into receipt
  from doers_private.organization_tool_runtime_receipts r
  where r.organization_id = p_organization_id
    and r.actor_id = request_actor_id and r.idempotency_key = p_idempotency_key
    and r.agent_id = p_agent_id and r.profile_id = p_profile_id;
  if found then
    if receipt.kind is distinct from p_kind or receipt.provider is distinct from p_provider
      or receipt.expected_updated_at is distinct from p_expected_updated_at then
      raise exception 'Idempotency key already used' using errcode = '40001';
    end if;
    return receipt.response;
  end if;

  select p.* into preference
  from public.organization_tool_preferences p
  where p.organization_id = p_organization_id and p.kind = p_kind
  for update;
  if preference.updated_at is distinct from p_expected_updated_at then
    raise exception 'Tool preference revision changed' using errcode = '40001';
  end if;

  previous_provider := preference.provider;
  if previous_provider is null then
    insert into public.organization_tool_preferences (organization_id, kind, provider, updated_by)
    values (p_organization_id, p_kind, p_provider, request_actor_id)
    on conflict (organization_id, kind) do nothing
    returning * into preference;
    if not found then
      raise exception 'Tool preference revision changed' using errcode = '40001';
    end if;
  elsif previous_provider <> p_provider then
    update public.organization_tool_preferences p
    set provider = p_provider, config = '{}', connection_ref = null, verified_at = null,
        updated_by = request_actor_id,
        updated_at = greatest(clock_timestamp(), preference.updated_at + interval '1 microsecond')
    where p.organization_id = p_organization_id and p.kind = p_kind
    returning p.* into preference;
  end if;

  result := jsonb_build_object(
    'organization_id', preference.organization_id,
    'kind', preference.kind,
    'provider', preference.provider,
    'config', preference.config,
    'connection_ref', preference.connection_ref,
    'verified_at', preference.verified_at,
    'updated_by', preference.updated_by,
    'updated_at', preference.updated_at
  );
  insert into doers_private.organization_tool_runtime_receipts
    (organization_id, actor_id, agent_id, profile_id, idempotency_key, kind, provider, expected_updated_at, previous_provider, response)
  values
    (p_organization_id, request_actor_id, p_agent_id, p_profile_id, p_idempotency_key, p_kind, p_provider, p_expected_updated_at, previous_provider, result);
  return result;
end;
$function$;
revoke all on function doers_private.set_organization_tool_runtime_preference(uuid, uuid, text, uuid, text, text, timestamptz, uuid)
  from public, anon, authenticated;
grant execute on function doers_private.set_organization_tool_runtime_preference(uuid, uuid, text, uuid, text, text, timestamptz, uuid)
  to doers_tool_runtime;

create function public.set_organization_tool_runtime_preference(
  p_organization_id uuid,
  p_agent_id uuid, p_profile_id text, p_actor_id uuid,
  p_kind text,
  p_provider text,
  p_expected_updated_at timestamptz,
  p_idempotency_key uuid
) returns jsonb
language sql security invoker set search_path = ''
as $function$
  select doers_private.set_organization_tool_runtime_preference($1, $2, $3, $4, $5, $6, $7, $8);
$function$;
revoke all on function public.set_organization_tool_runtime_preference(uuid, uuid, text, uuid, text, text, timestamptz, uuid)
  from public, anon, authenticated;
grant execute on function public.set_organization_tool_runtime_preference(uuid, uuid, text, uuid, text, text, timestamptz, uuid)
  to doers_tool_runtime;

create function public.record_organization_tool_runtime_verification(
  p_organization_id uuid, p_actor_id uuid, p_agent_id uuid, p_profile_id text,
  p_kind text, p_provider text, p_expected_updated_at timestamptz,
  p_idempotency_key uuid, p_config jsonb, p_connection_ref text, p_verified_at timestamptz
) returns jsonb language plpgsql security definer set search_path = ''
as $function$
begin
  perform doers_private.assert_tool_runtime_scope(p_organization_id, p_agent_id, p_profile_id);
  return doers_private.record_organization_tool_verification(
    p_organization_id, p_actor_id, p_agent_id, p_profile_id, p_kind, p_provider,
    p_expected_updated_at, p_idempotency_key, p_config, p_connection_ref, p_verified_at);
end;
$function$;
revoke all on function public.record_organization_tool_runtime_verification(uuid, uuid, uuid, text, text, text, timestamptz, uuid, jsonb, text, timestamptz)
  from public, anon, authenticated, doers_tool_verifier;
grant execute on function public.record_organization_tool_runtime_verification(uuid, uuid, uuid, text, text, text, timestamptz, uuid, jsonb, text, timestamptz)
  to doers_tool_runtime;

notify pgrst, 'reload schema';
commit;
