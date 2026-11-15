-- Administrative connection; all fixture rows and membership changes roll back.
begin;
insert into auth.users(id,email,raw_user_meta_data) values
 ('a4000000-0000-4000-8000-000000000001','owner-fixture@example.invalid','{"full_name":"Owner fixture"}'),
 ('a4000000-0000-4000-8000-000000000002','operator-fixture@example.invalid','{"name":"Diego fixture"}'),
 ('a4000000-0000-4000-8000-000000000003','viewer-fixture@example.invalid','{}'),
 ('a4000000-0000-4000-8000-000000000004','outside-fixture@example.invalid','{"role":"owner","organization_id":"a4100000-0000-4000-8000-000000000001"}'),
 ('a4000000-0000-4000-8000-000000000005','revoked-fixture@example.invalid','{}');
insert into public.organizations(id,name,slug) values
 ('a4100000-0000-4000-8000-000000000001','Directory fixture','work-directory-fixture');
insert into public.memberships(organization_id,user_id,role,status) values
 ('a4100000-0000-4000-8000-000000000001','a4000000-0000-4000-8000-000000000001','owner','active'),
 ('a4100000-0000-4000-8000-000000000001','a4000000-0000-4000-8000-000000000002','operator','active'),
 ('a4100000-0000-4000-8000-000000000001','a4000000-0000-4000-8000-000000000003','viewer','active'),
 ('a4100000-0000-4000-8000-000000000001','a4000000-0000-4000-8000-000000000005','operator','revoked');
set local role authenticated;
select set_config('request.jwt.claims','{"sub":"a4000000-0000-4000-8000-000000000001","role":"authenticated","is_anonymous":false}',true);
select set_config('request.jwt.claim.sub','a4000000-0000-4000-8000-000000000001',true);
do $$ begin
 if (select count(*) from public.organization_work_members('a4100000-0000-4000-8000-000000000001')) <> 3 then raise exception 'Active directory scope failed'; end if;
 if not exists(select 1 from public.organization_work_members('a4100000-0000-4000-8000-000000000001') where name='Diego fixture') then raise exception 'Display name failed'; end if;
 if exists(select 1 from public.organization_work_members('a4100000-0000-4000-8000-000000000001') where name like '%@%') then raise exception 'Full email exposed'; end if;
 if exists(select 1 from public.organization_work_members('a4100000-0000-4000-8000-000000000002')) then raise exception 'Foreign organization leaked'; end if;
 if exists(select 1 from public.organization_work_members('a4100000-0000-4000-8000-000000000001',100)) then raise exception 'Pagination repeated first page'; end if;
 if (select count(*) from public.memberships where organization_id='a4100000-0000-4000-8000-000000000001') <> 1 then raise exception 'Existing self-only RLS changed'; end if;
 begin perform * from public.organization_work_members('a4100000-0000-4000-8000-000000000001',-1); raise exception 'Negative offset accepted'; exception when invalid_parameter_value then null; end;
end $$;
-- A viewer can see colleagues but cannot read privileged auth data.
select set_config('request.jwt.claims','{"sub":"a4000000-0000-4000-8000-000000000003","role":"authenticated"}',true);
select set_config('request.jwt.claim.sub','a4000000-0000-4000-8000-000000000003',true);
do $$ begin
 if (select count(*) from public.organization_work_members('a4100000-0000-4000-8000-000000000001')) <> 3 then raise exception 'Viewer directory access failed'; end if;
 begin perform 1 from auth.users; raise exception 'Auth users exposed'; exception when insufficient_privilege then null; end;
end $$;
-- Metadata never grants membership.
select set_config('request.jwt.claims','{"sub":"a4000000-0000-4000-8000-000000000004","role":"authenticated","user_metadata":{"role":"owner","organization_id":"a4100000-0000-4000-8000-000000000001"}}',true);
select set_config('request.jwt.claim.sub','a4000000-0000-4000-8000-000000000004',true);
do $$ begin
 if exists(select 1 from public.organization_work_members('a4100000-0000-4000-8000-000000000001')) then raise exception 'Metadata granted access'; end if;
end $$;
-- Anonymous Auth account cannot use an otherwise active membership.
select set_config('request.jwt.claims','{"sub":"a4000000-0000-4000-8000-000000000001","role":"authenticated","is_anonymous":true}',true);
select set_config('request.jwt.claim.sub','a4000000-0000-4000-8000-000000000001',true);
do $$ begin
 if exists(select 1 from public.organization_work_members('a4100000-0000-4000-8000-000000000001')) then raise exception 'Anonymous Auth account allowed'; end if;
end $$;
-- Revocation works with the same JWT and leaves other members unaffected.
reset role;
update public.memberships set status='revoked' where organization_id='a4100000-0000-4000-8000-000000000001' and user_id='a4000000-0000-4000-8000-000000000001';
set local role authenticated;
select set_config('request.jwt.claims','{"sub":"a4000000-0000-4000-8000-000000000001","role":"authenticated"}',true);
select set_config('request.jwt.claim.sub','a4000000-0000-4000-8000-000000000001',true);
do $$ begin
 if exists(select 1 from public.organization_work_members('a4100000-0000-4000-8000-000000000001')) then raise exception 'Revocation failed'; end if;
end $$;
reset role;
set local role anon;
do $$ begin
 begin perform * from public.organization_work_members('a4100000-0000-4000-8000-000000000001'); raise exception 'Anon execute allowed'; exception when insufficient_privilege then null; end;
end $$;
reset role;
rollback;
select 'work member directory: role, organization, privacy, metadata, anonymous, revocation, pagination and unchanged RLS passed' as result;
