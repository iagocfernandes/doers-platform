begin;
-- A narrow read directory; existing self-only membership RLS stays unchanged.
create schema if not exists doers_private;
revoke all on schema doers_private from public, anon;
grant usage on schema doers_private to authenticated;

create function doers_private.organization_work_members(target_organization_id uuid, page_offset integer default 0)
returns table(id uuid, name text, role text)
language plpgsql stable security definer set search_path = ''
as $function$
begin
  if page_offset is null or page_offset < 0 then
    raise exception 'Invalid page offset' using errcode = '22023';
  end if;
  if (select auth.uid()) is null or (select auth.jwt()->>'is_anonymous') = 'true' or not exists (
    select 1 from public.memberships me
    where me.organization_id = target_organization_id and me.user_id = (select auth.uid()) and me.status = 'active'
  ) then
    return;
  end if;
  return query
    select m.user_id,
      left(coalesce(nullif(btrim(regexp_replace(coalesce(
        nullif(u.raw_user_meta_data->>'full_name',''), nullif(u.raw_user_meta_data->>'name',''),
        nullif(split_part(u.email,'@',1),''), 'Membro'), '[[:cntrl:]]', ' ', 'g')), ''), 'Membro'),160),
      m.role
    from public.memberships m join auth.users u on u.id = m.user_id
    where m.organization_id = target_organization_id and m.status = 'active'
    order by m.user_id limit 100 offset page_offset;
end;
$function$;
revoke all on function doers_private.organization_work_members(uuid,integer) from public, anon, authenticated;
grant execute on function doers_private.organization_work_members(uuid,integer) to authenticated;

-- Invoker wrapper is the only exposed RPC; the privileged helper is not an API schema.
create function public.organization_work_members(target_organization_id uuid, page_offset integer default 0)
returns table(id uuid, name text, role text)
language sql stable security invoker set search_path = ''
as $function$
  select * from doers_private.organization_work_members(target_organization_id,page_offset);
$function$;
revoke all on function public.organization_work_members(uuid,integer) from public, anon, authenticated;
grant execute on function public.organization_work_members(uuid,integer) to authenticated;
comment on function public.organization_work_members(uuid,integer) is 'Active organization task assignees: IDs, display names and member roles only. Membership checked from auth.uid in private helper.';
notify pgrst, 'reload schema';
commit;
