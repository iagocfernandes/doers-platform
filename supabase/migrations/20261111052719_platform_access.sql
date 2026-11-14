-- First SaaS slice: explicit organization membership and read-only agent catalog.
-- No runtime paths, provider secrets, automatic memberships or execution controls.
begin;

create table public.organizations (
  id uuid primary key default gen_random_uuid(),
  name text not null check (char_length(name) between 1 and 120),
  slug text not null unique check (slug ~ '^[a-z0-9][a-z0-9-]{0,62}$'),
  created_at timestamptz not null default now()
);

create table public.memberships (
  organization_id uuid not null references public.organizations(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null check (role in ('owner', 'operator', 'viewer')),
  status text not null default 'active' check (status in ('active', 'revoked')),
  created_at timestamptz not null default now(),
  primary key (organization_id, user_id)
);
create index memberships_user_access_idx on public.memberships(user_id, organization_id) where status = 'active';

create table public.agents (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  name text not null check (char_length(name) between 1 and 120),
  role text not null default '' check (char_length(role) <= 180),
  status text not null default 'active' check (status in ('active', 'paused', 'archived')),
  created_at timestamptz not null default now(),
  unique (organization_id, id)
);
create index agents_organization_idx on public.agents(organization_id);

alter table public.organizations enable row level security;
alter table public.memberships enable row level security;
alter table public.agents enable row level security;
alter table public.organizations force row level security;
alter table public.memberships force row level security;
alter table public.agents force row level security;

-- Do not inherit an existing project's broad default grants.
revoke all on public.organizations, public.memberships, public.agents from public, anon, authenticated;
grant usage on schema public to authenticated;
grant select on public.organizations, public.memberships, public.agents to authenticated;

-- Self-only membership policy avoids recursive membership lookup.
create policy membership_self_read on public.memberships for select to authenticated
using (user_id = (select auth.uid()) and status = 'active'
       and (select auth.jwt()->>'is_anonymous') is distinct from 'true');

create policy organization_member_read on public.organizations for select to authenticated
using (exists (
  select 1 from public.memberships m
  where m.organization_id = organizations.id and m.user_id = (select auth.uid()) and m.status = 'active'
));

create policy agent_member_read on public.agents for select to authenticated
using (exists (
  select 1 from public.memberships m
  where m.organization_id = agents.organization_id and m.user_id = (select auth.uid()) and m.status = 'active'
));

-- No INSERT/UPDATE/DELETE policies or grants: all roles are read-only in this slice.
-- Provisioning must run explicitly as an operator via a reviewed administrative path.
commit;
