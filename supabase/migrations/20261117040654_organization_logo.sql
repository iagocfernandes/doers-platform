begin;
alter table public.organizations
  add column logo_data_url text,
  add column logo_version uuid;
-- Issue a fresh version for every direct REST or API write to either logo column.
create function public.organization_logo_new_version() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  new.logo_version := gen_random_uuid();
  return new;
end;
$$;
revoke all on function public.organization_logo_new_version() from public, anon, authenticated;
create trigger organization_logo_version_before_update
  before update of logo_data_url, logo_version on public.organizations
  for each row execute function public.organization_logo_new_version();
-- The existing owner-only UPDATE policy applies to these columns as well.
grant update (logo_data_url, logo_version) on public.organizations to authenticated;
alter table public.organizations add constraint organization_logo_data_url_format
  check (logo_data_url is null or
    (char_length(logo_data_url) <= 98304 and
     logo_data_url ~ '^data:image/png;base64,iVBORw0KGgo[A-Za-z0-9+/]*={0,2}$' and
     (char_length(logo_data_url) - char_length('data:image/png;base64,')) % 4 = 0));
commit;
