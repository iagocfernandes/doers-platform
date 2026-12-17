-- A panel can recheck a consenting member's directory without retaining a Supabase session.
begin;
create schema doers_assistant_private;
revoke all on schema doers_assistant_private from public;
grant usage on schema doers_assistant_private to authenticated, anon;

create table doers_assistant_private.directory_keys (
    organization_id uuid not null,
    user_id uuid not null,
    fingerprint text not null check (fingerprint ~ '^[0-9a-f]{64}$'),
    primary key (organization_id, user_id),
    foreign key (organization_id, user_id) references public.memberships(organization_id, user_id) on delete cascade
);
alter table doers_assistant_private.directory_keys enable row level security;
revoke all on doers_assistant_private.directory_keys from public, authenticated, anon;

create function doers_assistant_private.bind_directory(target_org uuid, fingerprint text)
returns boolean language plpgsql security definer set search_path = '' as $$
declare actor uuid := auth.uid();
begin
    if actor is null or coalesce(auth.jwt()->>'is_anonymous','false') = 'true'
        or not exists(select 1 from public.memberships where user_id=actor and organization_id=target_org and status='active')
    then return false; end if;
    insert into doers_assistant_private.directory_keys values (target_org, actor, fingerprint)
    on conflict (organization_id,user_id) do update set fingerprint=excluded.fingerprint;
    return true;
end $$;
create function public.assistant_bind_directory(target_org uuid, fingerprint text)
returns boolean language sql security invoker set search_path = '' as $$
    select doers_assistant_private.bind_directory(target_org,fingerprint);
$$;

create function doers_assistant_private.lookup_directory(target_org uuid, actor uuid, proof text)
returns jsonb language sql stable security definer set search_path = '' as $$
    select jsonb_build_object('role', m.role, 'agents', coalesce((
        select jsonb_agg(jsonb_build_object('id',a.id,'organization_id',a.organization_id,
            'name',a.name,'role',a.role,'status',a.status) order by a.name,a.id)
        from public.agents a where a.organization_id=m.organization_id and a.status='active'
    ),'[]'::jsonb))
    from doers_assistant_private.directory_keys k
    join public.memberships m using (organization_id,user_id)
    join auth.users u on u.id=m.user_id
    where k.organization_id=target_org and k.user_id=actor and m.status='active'
      and (u.banned_until is null or u.banned_until <= now()) and u.deleted_at is null
      and proof ~ '^[0-9a-f]{64}$'
      and k.fingerprint=encode(sha256(convert_to(proof,'UTF8')),'hex');
$$;
create function public.assistant_lookup_directory(target_org uuid, actor uuid, proof text)
returns jsonb language sql stable security invoker set search_path = '' as $$
    select doers_assistant_private.lookup_directory(target_org,actor,proof);
$$;

revoke all on function doers_assistant_private.bind_directory(uuid,text), public.assistant_bind_directory(uuid,text),
    doers_assistant_private.lookup_directory(uuid,uuid,text), public.assistant_lookup_directory(uuid,uuid,text)
    from public, anon, authenticated;
grant execute on function doers_assistant_private.bind_directory(uuid,text), public.assistant_bind_directory(uuid,text) to authenticated;
grant execute on function doers_assistant_private.lookup_directory(uuid,uuid,text), public.assistant_lookup_directory(uuid,uuid,text) to anon;
notify pgrst, 'reload schema';
commit;
