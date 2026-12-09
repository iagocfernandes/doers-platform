begin;

create function doers_private.valid_tool_destination(provider text, config jsonb)
returns boolean language sql immutable set search_path = ''
as $function$
  select coalesce(octet_length(config::text) <= 4096 and
    jsonb_typeof(config->'destination_id') = 'string' and case provider
    when 'notion' then
      config - array['destination_id', 'fields'] = '{}'::jsonb
      and config->>'destination_id' ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
      and case when jsonb_typeof(config->'fields') = 'object' then
        (config->'fields') ?& array['title', 'assignee', 'status', 'due_at', 'description']
        and (config->'fields') - array['title', 'assignee', 'status', 'due_at', 'description'] = '{}'::jsonb
        and (select count(distinct v) = 5 and bool_and(
          jsonb_typeof(v) = 'string' and char_length(v #>> '{}') between 1 and 120
          and (v #>> '{}') = btrim(v #>> '{}') and (v #>> '{}') !~ '[[:cntrl:]]')
          from jsonb_each(config->'fields') as field(k, v))
      else false end
    when 'clickup' then
      config - 'destination_id' = '{}'::jsonb and config->>'destination_id' ~ '^[0-9]{1,24}$'
    when 'slack' then
      config - array['destination_id', 'team_id'] = '{}'::jsonb
      and config->>'destination_id' ~ '^[CG][A-Z0-9]{2,31}$'
      and (not config ? 'team_id' or (jsonb_typeof(config->'team_id') = 'string' and config->>'team_id' ~ '^T[A-Z0-9]{2,31}$'))
    when 'microsoft_teams' then
      config - array['destination_id', 'team_id'] = '{}'::jsonb
      and config->>'destination_id' ~ '^19:[A-Za-z0-9_-]{1,96}@thread[.]tacv2$'
      and jsonb_typeof(config->'team_id') = 'string'
      and config->>'team_id' ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
    else false end, false);
$function$;
revoke all on function doers_private.valid_tool_destination(text, jsonb) from public, anon, authenticated;

alter table public.organization_tool_preferences
  add constraint organization_tool_preferences_proof check (
    case when verified_at is null then connection_ref is null and config = '{}'::jsonb
    else isfinite(verified_at) and connection_ref is not null
      and connection_ref ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
      and doers_private.valid_tool_destination(provider, config)
    end
  );

-- Only a server issued JWT with this role can submit the broker's proof.
create role doers_tool_verifier nologin noinherit;
grant doers_tool_verifier to authenticator;
grant usage on schema public, doers_private to doers_tool_verifier;

create table doers_private.organization_tool_verification_receipts (
  organization_id uuid not null references public.organizations(id) on delete cascade,
  actor_id uuid not null,
  idempotency_key uuid not null,
  agent_id uuid not null,
  profile_id text not null,
  kind text not null,
  provider text not null,
  expected_updated_at timestamptz not null,
  config jsonb not null,
  response jsonb,
  created_at timestamptz not null default clock_timestamp(),
  primary key (organization_id, actor_id, idempotency_key)
);
alter table doers_private.organization_tool_verification_receipts enable row level security;
alter table doers_private.organization_tool_verification_receipts force row level security;
revoke all on doers_private.organization_tool_verification_receipts from public, anon, authenticated, doers_tool_verifier;

create function doers_private.record_organization_tool_verification(
  p_organization_id uuid, p_actor_id uuid, p_agent_id uuid, p_profile_id text,
  p_kind text, p_provider text, p_expected_updated_at timestamptz,
  p_idempotency_key uuid, p_config jsonb, p_connection_ref text, p_verified_at timestamptz
) returns jsonb language plpgsql security definer set search_path = ''
as $function$
declare
  preference public.organization_tool_preferences%rowtype;
  receipt doers_private.organization_tool_verification_receipts%rowtype;
  result jsonb;
begin
  perform 1 from public.organizations o
  join public.memberships m on m.organization_id = o.id
  join public.agents a on a.organization_id = o.id
  where o.id = p_organization_id and m.user_id = p_actor_id and m.role = 'owner' and m.status = 'active'
    and a.id = p_agent_id and a.status = 'active'
  for no key update of o for share of m, a;
  if not found then
    raise exception 'Active organization owner and agent required' using errcode = '42501';
  end if;

  if p_idempotency_key is null or p_expected_updated_at is null or not isfinite(p_expected_updated_at)
    or coalesce(p_profile_id !~ '^[a-z0-9][a-z0-9_-]{0,63}$', true)
    or not doers_private.valid_tool_destination(p_provider, p_config)
    or (p_connection_ref is null) <> (p_verified_at is null)
    or (p_verified_at is not null and (not isfinite(p_verified_at) or p_verified_at > clock_timestamp() + interval '1 minute'))
  then
    raise exception 'Invalid verification request' using errcode = '22023';
  end if;

  select r.* into receipt
  from doers_private.organization_tool_verification_receipts r
  where r.organization_id = p_organization_id and r.actor_id = p_actor_id and r.idempotency_key = p_idempotency_key;
  if found then
    if receipt.kind is distinct from p_kind or receipt.provider is distinct from p_provider
      or receipt.expected_updated_at is distinct from p_expected_updated_at
      or receipt.agent_id is distinct from p_agent_id or receipt.profile_id is distinct from p_profile_id
      or receipt.config is distinct from p_config then
      raise exception 'Verification idempotency key already used' using errcode = '40001';
    end if;
    if receipt.response is not null then
      return receipt.response;
    end if;
  end if;

  select p.* into preference from public.organization_tool_preferences p
  where p.organization_id = p_organization_id and p.kind = p_kind for update;
  if preference.updated_at is distinct from p_expected_updated_at or preference.provider is distinct from p_provider then
    raise exception 'Tool preference revision changed' using errcode = '40001';
  end if;
  if p_connection_ref is null then
    insert into doers_private.organization_tool_verification_receipts
      (organization_id, actor_id, idempotency_key, agent_id, profile_id, kind, provider, expected_updated_at, config)
    values
      (p_organization_id, p_actor_id, p_idempotency_key, p_agent_id, p_profile_id, p_kind, p_provider, p_expected_updated_at, p_config)
    on conflict (organization_id, actor_id, idempotency_key) do nothing;
    return null;
  end if;
  if receipt.idempotency_key is null then
    raise exception 'Verification preflight required' using errcode = '22023';
  end if;

  update public.organization_tool_preferences p
  set config = p_config, connection_ref = p_connection_ref, verified_at = p_verified_at,
      updated_by = p_actor_id,
      updated_at = greatest(clock_timestamp(), preference.updated_at + interval '1 microsecond')
  where p.organization_id = p_organization_id and p.kind = p_kind returning p.* into preference;

  result := to_jsonb(preference);
  update doers_private.organization_tool_verification_receipts
  set response = result where organization_id = p_organization_id and actor_id = p_actor_id and idempotency_key = p_idempotency_key;
  return result;
end;
$function$;
revoke all on function doers_private.record_organization_tool_verification(uuid, uuid, uuid, text, text, text, timestamptz, uuid, jsonb, text, timestamptz)
  from public, anon, authenticated;
grant execute on function doers_private.record_organization_tool_verification(uuid, uuid, uuid, text, text, text, timestamptz, uuid, jsonb, text, timestamptz)
  to doers_tool_verifier;

create function public.record_organization_tool_verification(
  p_organization_id uuid, p_actor_id uuid, p_agent_id uuid, p_profile_id text,
  p_kind text, p_provider text, p_expected_updated_at timestamptz,
  p_idempotency_key uuid, p_config jsonb, p_connection_ref text, p_verified_at timestamptz
) returns jsonb language sql security invoker set search_path = ''
as $function$
  select doers_private.record_organization_tool_verification($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11);
$function$;
revoke all on function public.record_organization_tool_verification(uuid, uuid, uuid, text, text, text, timestamptz, uuid, jsonb, text, timestamptz)
  from public, anon, authenticated;
grant execute on function public.record_organization_tool_verification(uuid, uuid, uuid, text, text, text, timestamptz, uuid, jsonb, text, timestamptz)
  to doers_tool_verifier;

-- The Office worker can recheck a run actor's role and choices with its own read-only token.
create role doers_tool_runtime nologin noinherit;
grant doers_tool_runtime to authenticator;
grant usage on schema public, doers_private to doers_tool_runtime;

create function doers_private.resolve_organization_tool_runtime(
  p_organization_id uuid, p_agent_id uuid, p_actor_id uuid
) returns jsonb language sql stable security definer set search_path = ''
as $function$
  select jsonb_build_object(
    'organization_id', m.organization_id, 'agent_id', a.id, 'actor_id', m.user_id, 'role', m.role,
    'preferences', coalesce((select jsonb_agg(to_jsonb(p) order by p.kind)
      from public.organization_tool_preferences p where p.organization_id = m.organization_id), '[]'::jsonb))
  from public.memberships m join public.agents a on a.organization_id = m.organization_id
  where m.organization_id = p_organization_id and m.user_id = p_actor_id and m.status = 'active'
    and a.id = p_agent_id and a.status = 'active'
    and auth.jwt()->>'organization_id' = p_organization_id::text
    and auth.jwt()->>'agent_id' = p_agent_id::text;
$function$;
revoke all on function doers_private.resolve_organization_tool_runtime(uuid, uuid, uuid)
  from public, anon, authenticated;
grant execute on function doers_private.resolve_organization_tool_runtime(uuid, uuid, uuid) to doers_tool_runtime;

create function public.resolve_organization_tool_runtime(
  p_organization_id uuid, p_agent_id uuid, p_actor_id uuid
) returns jsonb language sql stable security invoker set search_path = ''
as $function$
  select doers_private.resolve_organization_tool_runtime($1, $2, $3);
$function$;
revoke all on function public.resolve_organization_tool_runtime(uuid, uuid, uuid)
  from public, anon, authenticated, doers_tool_verifier;
grant execute on function public.resolve_organization_tool_runtime(uuid, uuid, uuid) to doers_tool_runtime;

notify pgrst, 'reload schema';
commit;
