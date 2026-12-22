-- One question for background work: is this person active in this organization, and with which role?
-- The caller has no user session, so it proves itself with a random credential bound to one organization.
-- It reads no names, conversations or agents and writes nothing. Only the SHA-256 is stored.
begin;
create table doers_private.member_access_credentials (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  secret_sha256 bytea not null unique check (octet_length(secret_sha256) = 32),
  label text not null check (char_length(label) between 1 and 120),
  status text not null default 'active' check (status in ('active', 'revoked')),
  created_at timestamptz not null default now()
);
alter table doers_private.member_access_credentials enable row level security;
alter table doers_private.member_access_credentials force row level security;
revoke all on doers_private.member_access_credentials from public, anon, authenticated;

-- Definer directly in public: a wrapper would require opening the private schema to anon.
create function public.member_access_check(target_organization_id uuid, target_user_id uuid, credential text)
returns text
language plpgsql stable security definer set search_path = ''
as $function$
begin
  if credential is null or credential !~ '^[A-Za-z0-9_-]{43}$' or not exists (
    select 1 from doers_private.member_access_credentials c
    where c.secret_sha256 = sha256(convert_to(credential, 'UTF8'))
      and c.organization_id = target_organization_id and c.status = 'active'
  ) then
    raise exception 'Access check refused' using errcode = '42501';
  end if;
  -- 'none' is explicit so that an empty or failed answer is never read as a revocation.
  return coalesce((
    select m.role from public.memberships m
    where m.organization_id = target_organization_id and m.user_id = target_user_id and m.status = 'active'
  ), 'none');
end;
$function$;
revoke all on function public.member_access_check(uuid,uuid,text) from public, anon, authenticated;
grant usage on schema public to anon;
grant execute on function public.member_access_check(uuid,uuid,text) to anon;
comment on function public.member_access_check(uuid,uuid,text) is 'Current role of one person for background work. Requires a credential bound to the organization; answers owner, operator, viewer or none.';
notify pgrst, 'reload schema';
commit;
