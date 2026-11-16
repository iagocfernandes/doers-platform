begin;
-- Existing membership self-read RLS enforces active, non-anonymous membership.
-- Never grant table-wide UPDATE: IDs, slugs and runtime bindings stay immutable.
revoke update on public.organizations from public, anon, authenticated;
grant update (name) on public.organizations to authenticated;
create policy organization_owner_update on public.organizations for update to authenticated
using (exists (
  select 1 from public.memberships m
  where m.organization_id = organizations.id and m.user_id = (select auth.uid())
    and m.status = 'active' and m.role = 'owner'
))
with check (exists (
  select 1 from public.memberships m
  where m.organization_id = organizations.id and m.user_id = (select auth.uid())
    and m.status = 'active' and m.role = 'owner'
));
-- Preserve existing rows; all future writes must contain a trimmed nonblank name.
alter table public.organizations add constraint organization_name_trimmed
  check (name = btrim(name) and char_length(name) between 1 and 120
         and name !~ '[[:cntrl:]]') not valid;
commit;
