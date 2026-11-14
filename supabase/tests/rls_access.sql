-- Run against an isolated Supabase database as an administrative role, after migration.
-- Transaction always rolls fixtures back. psql -v ON_ERROR_STOP=1 -f this_file.sql
begin;
insert into auth.users(id) values
 ('a0000000-0000-0000-0000-000000000001'),
 ('b0000000-0000-0000-0000-000000000001'),
 ('c0000000-0000-0000-0000-000000000001');
insert into public.organizations(id,name,slug) values
 ('a1000000-0000-0000-0000-000000000001','Test tenant A','rls-fixture-a'),
 ('b1000000-0000-0000-0000-000000000001','Test tenant B','rls-fixture-b');
insert into public.memberships(organization_id,user_id,role) values
 ('a1000000-0000-0000-0000-000000000001','a0000000-0000-0000-0000-000000000001','owner'),
 ('b1000000-0000-0000-0000-000000000001','b0000000-0000-0000-0000-000000000001','viewer');
insert into public.agents(id,organization_id,name) values
 ('a2000000-0000-0000-0000-000000000001','a1000000-0000-0000-0000-000000000001','Agent A'),
 ('b2000000-0000-0000-0000-000000000001','b1000000-0000-0000-0000-000000000001','Agent B');

set local role authenticated;
select set_config('request.jwt.claims','{"sub":"a0000000-0000-0000-0000-000000000001","role":"authenticated","is_anonymous":false}',true);
select set_config('request.jwt.claim.sub','a0000000-0000-0000-0000-000000000001',true);
do $$ begin
 if (select count(*) from public.organizations where slug like 'rls-fixture-%') <> 1 then raise exception 'Tenant A organization isolation failed'; end if;
 if (select count(*) from public.agents where id in ('a2000000-0000-0000-0000-000000000001','b2000000-0000-0000-0000-000000000001')) <> 1 then raise exception 'Tenant A agent isolation failed'; end if;
 if exists(select 1 from public.agents where id='b2000000-0000-0000-0000-000000000001') then raise exception 'Forged agent ID leaked'; end if;
 if exists(select 1 from public.memberships where user_id='b0000000-0000-0000-0000-000000000001') then raise exception 'Other member leaked'; end if;
 begin
  insert into public.memberships(organization_id,user_id,role) values ('b1000000-0000-0000-0000-000000000001','a0000000-0000-0000-0000-000000000001','owner');
  raise exception 'Self-enrollment allowed';
 exception when insufficient_privilege then null; end;
 begin
  update public.agents set organization_id='a1000000-0000-0000-0000-000000000001' where id='b2000000-0000-0000-0000-000000000001';
  raise exception 'Agent reassignment allowed';
 exception when insufficient_privilege then null; end;
 begin
  delete from public.organizations where id='a1000000-0000-0000-0000-000000000001';
  raise exception 'Organization deletion allowed';
 exception when insufficient_privilege then null; end;
end $$;

select set_config('request.jwt.claims','{"sub":"b0000000-0000-0000-0000-000000000001","role":"authenticated","is_anonymous":false,"user_metadata":{"organization_id":"a1000000-0000-0000-0000-000000000001","role":"owner"}}',true);
select set_config('request.jwt.claim.sub','b0000000-0000-0000-0000-000000000001',true);
do $$ begin
 if (select count(*) from public.agents where id in ('a2000000-0000-0000-0000-000000000001','b2000000-0000-0000-0000-000000000001')) <> 1 then raise exception 'Tenant B agent isolation failed'; end if;
 if exists(select 1 from public.organizations where id='a1000000-0000-0000-0000-000000000001') then raise exception 'Editable user metadata granted access'; end if;
end $$;

-- An authenticated account with no membership has no organization or agent access.
select set_config('request.jwt.claims','{"sub":"c0000000-0000-0000-0000-000000000001","role":"authenticated"}',true);
select set_config('request.jwt.claim.sub','c0000000-0000-0000-0000-000000000001',true);
do $$ begin
 if exists(select 1 from public.organizations where slug like 'rls-fixture-%') or
    exists(select 1 from public.agents where id in ('a2000000-0000-0000-0000-000000000001','b2000000-0000-0000-0000-000000000001')) then raise exception 'Non-member read allowed'; end if;
end $$;

-- Revocation takes effect without refreshing the JWT.
reset role;
update public.memberships set status='revoked' where user_id='a0000000-0000-0000-0000-000000000001';
set local role authenticated;
select set_config('request.jwt.claims','{"sub":"a0000000-0000-0000-0000-000000000001","role":"authenticated"}',true);
select set_config('request.jwt.claim.sub','a0000000-0000-0000-0000-000000000001',true);
do $$ begin
 if exists(select 1 from public.agents where id='a2000000-0000-0000-0000-000000000001') then raise exception 'Revoked member read allowed'; end if;
end $$;

reset role;
set local role anon;
do $$ begin
 begin perform 1 from public.organizations; raise exception 'Anonymous catalog read allowed';
 exception when insufficient_privilege then null; end;
 begin perform 1 from public.memberships; raise exception 'Anonymous membership read allowed';
 exception when insufficient_privilege then null; end;
 begin perform 1 from public.agents; raise exception 'Anonymous agent read allowed';
 exception when insufficient_privilege then null; end;
end $$;
reset role;
rollback;
