begin;
-- Existing workspaces retain their normal entry point. Newly provisioned owners see setup.
alter table public.organizations add column whatsapp_onboarding text not null default 'deferred'
  check (whatsapp_onboarding in ('pending', 'deferred', 'done'));
alter table public.organizations alter column whatsapp_onboarding set default 'pending';
-- The existing organization_owner_update policy scopes column writes to active owners.
grant update (whatsapp_onboarding) on public.organizations to authenticated;
commit;
