begin;

create table public.organization_tool_preferences (
  organization_id uuid not null references public.organizations(id) on delete cascade,
  kind text not null,
  provider text not null,
  config jsonb not null default '{}' check (jsonb_typeof(config) = 'object'),
  connection_ref text,
  verified_at timestamptz,
  updated_by uuid not null,
  updated_at timestamptz not null default clock_timestamp() check (isfinite(updated_at)),
  primary key (organization_id, kind),
  constraint organization_tool_preferences_kind_provider check (
    (kind = 'tasks' and provider in ('doers', 'notion', 'clickup')) or
    (kind = 'communication' and provider in ('doers', 'slack', 'microsoft_teams'))
  )
);
alter table public.organization_tool_preferences enable row level security;
alter table public.organization_tool_preferences force row level security;
revoke all on public.organization_tool_preferences from public, anon, authenticated;
grant select on public.organization_tool_preferences to authenticated;

create policy organization_tool_preferences_member_read
on public.organization_tool_preferences for select to authenticated
using (exists (
  select 1 from public.memberships m
  where m.organization_id = organization_tool_preferences.organization_id
    and m.user_id = (select auth.uid()) and m.status = 'active'
));

-- The same record provides an audit entry and an exact response for retries.
create table doers_private.organization_tool_preference_receipts (
  organization_id uuid not null references public.organizations(id) on delete cascade,
  actor_id uuid not null,
  idempotency_key uuid not null,
  kind text not null,
  provider text not null,
  expected_updated_at timestamptz,
  previous_provider text,
  response jsonb not null,
  created_at timestamptz not null default clock_timestamp(),
  primary key (organization_id, actor_id, idempotency_key)
);
alter table doers_private.organization_tool_preference_receipts enable row level security;
alter table doers_private.organization_tool_preference_receipts force row level security;
revoke all on doers_private.organization_tool_preference_receipts from public, anon, authenticated;

create function doers_private.set_organization_tool_preference(
  p_organization_id uuid,
  p_kind text,
  p_provider text,
  p_expected_updated_at timestamptz,
  p_idempotency_key uuid
) returns jsonb
language plpgsql security definer set search_path = ''
as $function$
declare
  request_actor_id uuid := auth.uid();
  preference public.organization_tool_preferences%rowtype;
  receipt doers_private.organization_tool_preference_receipts%rowtype;
  previous_provider text;
  result jsonb;
begin
  if request_actor_id is null or (auth.jwt()->>'is_anonymous') = 'true' then
    raise exception 'Active organization owner required' using errcode = '42501';
  end if;

  -- Serialize writes across kinds, including first inserts and receipt keys.
  -- Hold the membership lock until commit so a concurrent revocation cannot race the write.
  perform 1
  from public.organizations o
  join public.memberships m on m.organization_id = o.id
  where o.id = p_organization_id and m.user_id = request_actor_id
    and m.role = 'owner' and m.status = 'active'
  for no key update of o for share of m;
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
  from doers_private.organization_tool_preference_receipts r
  where r.organization_id = p_organization_id
    and r.actor_id = request_actor_id and r.idempotency_key = p_idempotency_key;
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
  insert into doers_private.organization_tool_preference_receipts
    (organization_id, actor_id, idempotency_key, kind, provider, expected_updated_at, previous_provider, response)
  values
    (p_organization_id, request_actor_id, p_idempotency_key, p_kind, p_provider, p_expected_updated_at, previous_provider, result);
  return result;
end;
$function$;
revoke all on function doers_private.set_organization_tool_preference(uuid, text, text, timestamptz, uuid)
  from public, anon, authenticated;
grant execute on function doers_private.set_organization_tool_preference(uuid, text, text, timestamptz, uuid)
  to authenticated;

create function public.set_organization_tool_preference(
  p_organization_id uuid,
  p_kind text,
  p_provider text,
  p_expected_updated_at timestamptz,
  p_idempotency_key uuid
) returns jsonb
language sql security invoker set search_path = ''
as $function$
  select doers_private.set_organization_tool_preference($1, $2, $3, $4, $5);
$function$;
revoke all on function public.set_organization_tool_preference(uuid, text, text, timestamptz, uuid)
  from public, anon, authenticated;
grant execute on function public.set_organization_tool_preference(uuid, text, text, timestamptz, uuid)
  to authenticated;

notify pgrst, 'reload schema';
commit;
