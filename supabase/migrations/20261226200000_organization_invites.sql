-- The owner invites a colleague with a one-time link. Nothing here changes who already has access.
-- The link is the proof; the e-mail only narrows who may use it. Only the SHA-256 of the link is stored.
begin;
create table doers_private.organization_invites (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  email text not null check (char_length(email) <= 254 and email = lower(email)),
  role text not null check (role in ('operator', 'viewer')),
  token_sha256 bytea not null unique check (octet_length(token_sha256) = 32),
  -- No reference to auth.users: the record outlives a deleted account.
  created_by uuid not null,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null default now() + interval '7 days',
  cancelled_at timestamptz,
  accepted_at timestamptz,
  accepted_by uuid,
  check ((accepted_at is null) = (accepted_by is null))
);
create unique index organization_invites_open_idx on doers_private.organization_invites(organization_id, email)
  where accepted_at is null and cancelled_at is null;
alter table doers_private.organization_invites enable row level security;
alter table doers_private.organization_invites force row level security;
revoke all on doers_private.organization_invites from public, anon, authenticated;

-- An invite stops working when it is used, cancelled or expired, or when its author is no longer an owner.
create function doers_private.open_invite(token text)
returns uuid
language sql stable security definer set search_path = ''
as $function$
  select i.id from doers_private.organization_invites i
  where token ~ '^[0-9a-f]{64}$' and i.token_sha256 = sha256(convert_to(token, 'UTF8'))
    and i.accepted_at is null and i.cancelled_at is null and i.expires_at > now()
    and exists (select 1 from public.memberships m where m.organization_id = i.organization_id
      and m.user_id = i.created_by and m.role = 'owner' and m.status = 'active');
$function$;
revoke all on function doers_private.open_invite(text) from public, anon, authenticated;

create function doers_private.organization_invites(target_organization_id uuid)
returns table(id uuid, email text, role text, created_at timestamptz, expires_at timestamptz, expired boolean)
language plpgsql stable security definer set search_path = ''
as $function$
begin
  if not doers_private.is_organization_owner(target_organization_id) then
    raise exception 'Owner access required' using errcode = '42501';
  end if;
  return query
    select i.id, i.email, i.role, i.created_at, i.expires_at, i.expires_at <= now()
    from doers_private.organization_invites i
    where i.organization_id = target_organization_id and i.accepted_at is null and i.cancelled_at is null
    order by i.created_at, i.id;
end;
$function$;
revoke all on function doers_private.organization_invites(uuid) from public, anon, authenticated;
grant execute on function doers_private.organization_invites(uuid) to authenticated;

create function doers_private.organization_invite_create(target_organization_id uuid, invited_email text, invited_role text)
returns table(outcome text, token text)
language plpgsql volatile security definer set search_path = ''
as $function$
declare address text := lower(btrim(invited_email)); standing text; secret text;
begin
  if not doers_private.is_organization_owner(target_organization_id) then
    raise exception 'Owner access required' using errcode = '42501';
  end if;
  if invited_role is null or invited_role not in ('operator', 'viewer') or address is null
     or char_length(address) > 254 or address !~ '^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$' then
    raise exception 'Invalid invite' using errcode = '22023';
  end if;
  -- One at a time per organization, so two tabs cannot leave two open links for the same person.
  perform 1 from public.organizations o where o.id = target_organization_id for no key update;
  select m.status into standing from public.memberships m join auth.users u on u.id = m.user_id
    where m.organization_id = target_organization_id and lower(u.email) = address
    order by m.status limit 1;
  if standing = 'active' then return query select 'member', null::text; return; end if;
  if standing = 'revoked' then return query select 'removed', null::text; return; end if;
  update doers_private.organization_invites i set cancelled_at = now()
    where i.organization_id = target_organization_id and i.email = address and i.accepted_at is null and i.cancelled_at is null;
  if (select count(*) from doers_private.organization_invites i where i.organization_id = target_organization_id
      and i.accepted_at is null and i.cancelled_at is null) >= 100 then
    return query select 'limit', null::text; return;
  end if;
  -- Two random UUIDs: 244 unpredictable bits, without depending on an extension.
  secret := replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '');
  insert into doers_private.organization_invites(organization_id, email, role, token_sha256, created_by)
    values (target_organization_id, address, invited_role, sha256(convert_to(secret, 'UTF8')), (select auth.uid()));
  return query select 'created', secret;
end;
$function$;
revoke all on function doers_private.organization_invite_create(uuid,text,text) from public, anon, authenticated;
grant execute on function doers_private.organization_invite_create(uuid,text,text) to authenticated;

create function doers_private.organization_invite_cancel(target_organization_id uuid, target_invite_id uuid)
returns text
language plpgsql volatile security definer set search_path = ''
as $function$
declare current doers_private.organization_invites;
begin
  if not doers_private.is_organization_owner(target_organization_id) then
    raise exception 'Owner access required' using errcode = '42501';
  end if;
  select * into current from doers_private.organization_invites i
    where i.organization_id = target_organization_id and i.id = target_invite_id for update;
  if not found then return 'missing'; end if;
  if current.accepted_at is not null then return 'accepted'; end if;
  if current.cancelled_at is null then
    update doers_private.organization_invites i set cancelled_at = now() where i.id = current.id;
  end if;
  return 'cancelled';
end;
$function$;
revoke all on function doers_private.organization_invite_cancel(uuid,uuid) from public, anon, authenticated;
grant execute on function doers_private.organization_invite_cancel(uuid,uuid) to authenticated;

create function doers_private.organization_invite_accept(token text)
returns table(outcome text, organization_id uuid)
language plpgsql volatile security definer set search_path = ''
as $function$
declare person uuid := (select auth.uid()); invite doers_private.organization_invites; standing text;
begin
  if person is null or (select auth.jwt()->>'is_anonymous') is not distinct from 'true' then
    raise exception 'Account required' using errcode = '42501';
  end if;
  select * into invite from doers_private.organization_invites i
    where token ~ '^[0-9a-f]{64}$' and i.token_sha256 = sha256(convert_to(token, 'UTF8')) for update;
  if not found then return query select 'invalid', null::uuid; return; end if;
  select m.status into standing from public.memberships m
    where m.organization_id = invite.organization_id and m.user_id = person;
  -- The first answer may have been lost: repeating by the same person is harmless.
  if invite.accepted_by = person and standing = 'active' then
    return query select 'accepted', invite.organization_id; return;
  end if;
  if doers_private.open_invite(token) is distinct from invite.id then
    return query select 'invalid', null::uuid; return;
  end if;
  if not exists (select 1 from auth.users u where u.id = person and lower(u.email) = invite.email) then
    return query select 'other_account', null::uuid; return;
  end if;
  -- Only the owner gives access back. An invite never undoes a removal nor changes a role.
  if standing = 'revoked' then return query select 'invalid', null::uuid; return; end if;
  if standing is null then
    insert into public.memberships(organization_id, user_id, role) values (invite.organization_id, person, invite.role);
  end if;
  update doers_private.organization_invites i set accepted_at = now(), accepted_by = person where i.id = invite.id;
  return query select 'accepted', invite.organization_id;
end;
$function$;
revoke all on function doers_private.organization_invite_accept(text) from public, anon, authenticated;
grant execute on function doers_private.organization_invite_accept(text) to authenticated;

-- Invoker wrappers, as in organization_people.
create function public.organization_invites(target_organization_id uuid)
returns table(id uuid, email text, role text, created_at timestamptz, expires_at timestamptz, expired boolean)
language sql stable security invoker set search_path = ''
as $function$ select * from doers_private.organization_invites(target_organization_id); $function$;
create function public.organization_invite_create(target_organization_id uuid, invited_email text, invited_role text)
returns table(outcome text, token text)
language sql volatile security invoker set search_path = ''
as $function$ select * from doers_private.organization_invite_create(target_organization_id, invited_email, invited_role); $function$;
create function public.organization_invite_cancel(target_organization_id uuid, target_invite_id uuid)
returns text
language sql volatile security invoker set search_path = ''
as $function$ select doers_private.organization_invite_cancel(target_organization_id, target_invite_id); $function$;
create function public.organization_invite_accept(token text)
returns table(outcome text, organization_id uuid)
language sql volatile security invoker set search_path = ''
as $function$ select * from doers_private.organization_invite_accept(token); $function$;
revoke all on function public.organization_invites(uuid) from public, anon, authenticated;
revoke all on function public.organization_invite_create(uuid,text,text) from public, anon, authenticated;
revoke all on function public.organization_invite_cancel(uuid,uuid) from public, anon, authenticated;
revoke all on function public.organization_invite_accept(text) from public, anon, authenticated;
grant execute on function public.organization_invites(uuid) to authenticated;
grant execute on function public.organization_invite_create(uuid,text,text) to authenticated;
grant execute on function public.organization_invite_cancel(uuid,uuid) to authenticated;
grant execute on function public.organization_invite_accept(text) to authenticated;

-- Before signing in, the person only has the link. Definer directly in public, as in member_access_check:
-- a wrapper would require opening the private schema to anon.
create function public.organization_invite_preview(token text)
returns table(organization_name text, email text, role text, expires_at timestamptz)
language sql stable security definer set search_path = ''
as $function$
  select o.name, i.email, i.role, i.expires_at
  from doers_private.organization_invites i join public.organizations o on o.id = i.organization_id
  where i.id = doers_private.open_invite(token);
$function$;
revoke all on function public.organization_invite_preview(text) from public, anon, authenticated;
grant execute on function public.organization_invite_preview(text) to anon, authenticated;

-- Auth hook "Before User Created". Inert until someone turns it on in the Supabase dashboard.
-- With it on, an account is only created for an invited e-mail, by who holds the link. The browser sends
-- the SHA-256 of the link, which cannot be used to accept the invite, so the link never stays in the account.
create function public.hook_invited_signup(event jsonb)
returns jsonb
language plpgsql stable security definer set search_path = ''
as $function$
begin
  if exists (
    select 1 from doers_private.organization_invites i
    where i.email = lower(event->'user'->>'email')
      and encode(i.token_sha256, 'hex') = event->'user'->'user_metadata'->>'invite_proof'
      and i.accepted_at is null and i.cancelled_at is null and i.expires_at > now()
      and exists (select 1 from public.memberships m where m.organization_id = i.organization_id
        and m.user_id = i.created_by and m.role = 'owner' and m.status = 'active')
  ) then
    return '{}'::jsonb;
  end if;
  return jsonb_build_object('error', jsonb_build_object('http_code', 403, 'message', 'Signup requires an open invite'));
end;
$function$;
revoke all on function public.hook_invited_signup(jsonb) from public, anon, authenticated;
grant usage on schema public to supabase_auth_admin;
grant execute on function public.hook_invited_signup(jsonb) to supabase_auth_admin;

comment on function public.organization_invites(uuid) is 'Open invites of one organization. Owner only, checked from auth.uid. Never returns the link.';
comment on function public.organization_invite_create(uuid,text,text) is 'Owner invites an operator or viewer. The link is returned once and replaces an open one for the same e-mail.';
comment on function public.organization_invite_cancel(uuid,uuid) is 'Owner cancels an open invite.';
comment on function public.organization_invite_accept(text) is 'The signed-in person joins the organization of an open invite addressed to the own e-mail.';
comment on function public.organization_invite_preview(text) is 'What an open invite offers. Requires the link; anything else returns no rows.';
comment on function public.hook_invited_signup(jsonb) is 'Auth hook: refuses a new account without an open invite.';
notify pgrst, 'reload schema';
commit;
