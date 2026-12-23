begin;

create schema if not exists doers_private;

create table doers_private.chief_whatsapp_membership_probes (
    token_hash bytea primary key check (pg_catalog.octet_length(token_hash) = 32),
    organization_id uuid not null,
    agent_id uuid not null,
    actor_id uuid not null,
    unique (organization_id, agent_id, actor_id),
    foreign key (organization_id, agent_id)
        references public.agents (organization_id, id) on delete cascade,
    foreign key (organization_id, actor_id)
        references public.memberships (organization_id, user_id) on delete cascade
);

alter table doers_private.chief_whatsapp_membership_probes enable row level security;
revoke all on doers_private.chief_whatsapp_membership_probes from public, anon, authenticated, service_role;

-- A credential can check just its own binding. The response cannot enumerate
-- members or agents. Only an administrator can register the hash of a token.
create function doers_private.chief_whatsapp_owner_active(
    probe_token text, target_organization_id uuid, target_agent_id uuid, target_actor_id uuid
)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
    select case
        when probe_token ~ '^[a-f0-9]{64}$' then exists (
            select 1
            from doers_private.chief_whatsapp_membership_probes as p
            join public.memberships as m
              on (m.organization_id, m.user_id) = (p.organization_id, p.actor_id)
            join public.agents as a
              on (a.organization_id, a.id) = (p.organization_id, p.agent_id)
            where p.token_hash = pg_catalog.sha256(pg_catalog.decode(probe_token, 'hex'))
              and (p.organization_id, p.agent_id, p.actor_id) =
                  (target_organization_id, target_agent_id, target_actor_id)
              and m.role = 'owner' and m.status = 'active' and a.status = 'active'
        )
        else false
    end
$$;

revoke all on function doers_private.chief_whatsapp_owner_active(text, uuid, uuid, uuid)
    from public, anon, authenticated, service_role;
grant execute on function doers_private.chief_whatsapp_owner_active(text, uuid, uuid, uuid) to anon;

-- A parsed SQL body resolves the internal helper at creation. The API role
-- needs EXECUTE on that helper but does not need USAGE on its schema.
create function public.chief_whatsapp_owner_active(
    probe_token text, target_organization_id uuid, target_agent_id uuid, target_actor_id uuid
)
returns boolean
language sql
stable
security invoker
set search_path = ''
return doers_private.chief_whatsapp_owner_active(
    probe_token, target_organization_id, target_agent_id, target_actor_id
);

revoke all on function public.chief_whatsapp_owner_active(text, uuid, uuid, uuid)
    from public, anon, authenticated, service_role;
grant execute on function public.chief_whatsapp_owner_active(text, uuid, uuid, uuid) to anon;

commit;
