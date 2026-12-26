-- The owner sees who has access and removes it, gives it back or changes the role.
-- memberships stays read-only for every session: the only way to write is the function below.
begin;
create table doers_private.membership_changes (
  id bigint generated always as identity primary key,
  organization_id uuid not null references public.organizations(id) on delete cascade,
  -- No reference to auth.users: the record outlives a deleted account.
  user_id uuid not null,
  actor_id uuid not null,
  role text not null check (role in ('operator', 'viewer')),
  status text not null check (status in ('active', 'revoked')),
  created_at timestamptz not null default now()
);
create index membership_changes_person_idx on doers_private.membership_changes(organization_id, user_id, id desc);
alter table doers_private.membership_changes enable row level security;
alter table doers_private.membership_changes force row level security;
revoke all on doers_private.membership_changes from public, anon, authenticated;

create function doers_private.is_organization_owner(target_organization_id uuid)
returns boolean
language sql stable security definer set search_path = ''
as $function$
  select (select auth.uid()) is not null and (select auth.jwt()->>'is_anonymous') is distinct from 'true' and exists (
    select 1 from public.memberships m
    where m.organization_id = target_organization_id and m.user_id = (select auth.uid())
      and m.status = 'active' and m.role = 'owner');
$function$;
revoke all on function doers_private.is_organization_owner(uuid) from public, anon, authenticated;

create function doers_private.organization_people(target_organization_id uuid)
returns table(id uuid, name text, email text, role text, status text, changed_at timestamptz, changed_by_you boolean)
language plpgsql stable security definer set search_path = ''
as $function$
begin
  if not doers_private.is_organization_owner(target_organization_id) then
    raise exception 'Owner access required' using errcode = '42501';
  end if;
  return query
    select m.user_id,
      left(coalesce(nullif(btrim(regexp_replace(coalesce(
        nullif(u.raw_user_meta_data->>'full_name',''), nullif(u.raw_user_meta_data->>'name',''),
        nullif(split_part(u.email,'@',1),''), 'Membro'), '[[:cntrl:]]', ' ', 'g')), ''), 'Membro'),160),
      u.email::text, m.role, m.status, c.created_at, c.actor_id = (select auth.uid())
    from public.memberships m join auth.users u on u.id = m.user_id
    left join lateral (
      select h.created_at, h.actor_id from doers_private.membership_changes h
      where h.organization_id = m.organization_id and h.user_id = m.user_id order by h.id desc limit 1
    ) c on true
    where m.organization_id = target_organization_id
    order by m.created_at, m.user_id limit 500;
end;
$function$;
revoke all on function doers_private.organization_people(uuid) from public, anon, authenticated;
grant execute on function doers_private.organization_people(uuid) to authenticated;

create function doers_private.organization_person_change(
  target_organization_id uuid, target_user_id uuid, expected_role text, expected_status text, new_role text, new_status text)
returns text
language plpgsql volatile security definer set search_path = ''
as $function$
declare current public.memberships;
begin
  if not doers_private.is_organization_owner(target_organization_id) then
    raise exception 'Owner access required' using errcode = '42501';
  end if;
  if new_role is null or new_role not in ('operator', 'viewer') or new_status is null or new_status not in ('active', 'revoked') then
    raise exception 'Invalid access' using errcode = '22023';
  end if;
  select * into current from public.memberships m
    where m.organization_id = target_organization_id and m.user_id = target_user_id for update;
  if not found then return 'missing'; end if;
  -- No owner can be removed or demoted here, so an organization is never left without one.
  if current.role = 'owner' then return 'protected'; end if;
  if current.role = new_role and current.status = new_status then return 'unchanged'; end if;
  if current.role is distinct from expected_role or current.status is distinct from expected_status then return 'conflict'; end if;
  update public.memberships m set role = new_role, status = new_status
    where m.organization_id = target_organization_id and m.user_id = target_user_id;
  insert into doers_private.membership_changes(organization_id, user_id, actor_id, role, status)
    values (target_organization_id, target_user_id, (select auth.uid()), new_role, new_status);
  return 'changed';
end;
$function$;
revoke all on function doers_private.organization_person_change(uuid,uuid,text,text,text,text) from public, anon, authenticated;
grant execute on function doers_private.organization_person_change(uuid,uuid,text,text,text,text) to authenticated;

-- Invoker wrappers are the only exposed RPCs, as in organization_work_members.
create function public.organization_people(target_organization_id uuid)
returns table(id uuid, name text, email text, role text, status text, changed_at timestamptz, changed_by_you boolean)
language sql stable security invoker set search_path = ''
as $function$ select * from doers_private.organization_people(target_organization_id); $function$;
create function public.organization_person_change(
  target_organization_id uuid, target_user_id uuid, expected_role text, expected_status text, new_role text, new_status text)
returns text
language sql volatile security invoker set search_path = ''
as $function$ select doers_private.organization_person_change(target_organization_id, target_user_id, expected_role, expected_status, new_role, new_status); $function$;
revoke all on function public.organization_people(uuid) from public, anon, authenticated;
revoke all on function public.organization_person_change(uuid,uuid,text,text,text,text) from public, anon, authenticated;
grant execute on function public.organization_people(uuid) to authenticated;
grant execute on function public.organization_person_change(uuid,uuid,text,text,text,text) to authenticated;
comment on function public.organization_people(uuid) is 'People of one organization, removed ones included, with e-mail. Owner only, checked from auth.uid.';
comment on function public.organization_person_change(uuid,uuid,text,text,text,text) is 'Owner removes, gives back or changes the access of an operator or viewer. Never touches an owner.';
notify pgrst, 'reload schema';
commit;
