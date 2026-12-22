-- Administrative connection; every fixture rolls back. The credentials below are test values.
begin;
insert into auth.users(id) values
 ('a5000000-0000-4000-8000-000000000001'),('a5000000-0000-4000-8000-000000000002'),('a5000000-0000-4000-8000-000000000003');
insert into public.organizations(id,name,slug) values
 ('a5100000-0000-4000-8000-000000000001','Access fixture A','access-fixture-a'),
 ('a5100000-0000-4000-8000-000000000002','Access fixture B','access-fixture-b');
insert into public.memberships(organization_id,user_id,role,status) values
 ('a5100000-0000-4000-8000-000000000001','a5000000-0000-4000-8000-000000000001','owner','active'),
 ('a5100000-0000-4000-8000-000000000001','a5000000-0000-4000-8000-000000000002','operator','revoked'),
 ('a5100000-0000-4000-8000-000000000002','a5000000-0000-4000-8000-000000000003','operator','active');
insert into doers_private.member_access_credentials(organization_id,secret_sha256,label) values
 ('a5100000-0000-4000-8000-000000000001',sha256(convert_to(repeat('a',43),'UTF8')),'fixture A'),
 ('a5100000-0000-4000-8000-000000000002',sha256(convert_to(repeat('b',43),'UTF8')),'fixture B');

set local role anon;
do $$ declare refused text; begin
 if public.member_access_check('a5100000-0000-4000-8000-000000000001','a5000000-0000-4000-8000-000000000001',repeat('a',43)) <> 'owner' then raise exception 'Active role failed'; end if;
 if public.member_access_check('a5100000-0000-4000-8000-000000000001','a5000000-0000-4000-8000-000000000002',repeat('a',43)) <> 'none' then raise exception 'Revoked member still active'; end if;
 if public.member_access_check('a5100000-0000-4000-8000-000000000001','a5000000-0000-4000-8000-000000000003',repeat('a',43)) <> 'none' then raise exception 'Role leaked from another organization'; end if;
 foreach refused in array array[repeat('b',43), repeat('c',43), '', 'short', null] loop
  begin perform public.member_access_check('a5100000-0000-4000-8000-000000000001','a5000000-0000-4000-8000-000000000001',refused); raise exception 'Credential accepted';
  exception when insufficient_privilege then null; end;
 end loop;
 begin perform public.member_access_check('a5100000-0000-4000-8000-000000000002','a5000000-0000-4000-8000-000000000003',repeat('a',43)); raise exception 'Credential reached another organization';
 exception when insufficient_privilege then null; end;
 begin perform 1 from public.memberships; raise exception 'Anon reads memberships'; exception when insufficient_privilege then null; end;
 begin perform 1 from doers_private.member_access_credentials; raise exception 'Anon reads credentials'; exception when insufficient_privilege then null; end;
end $$;
reset role;
set local role authenticated;
do $$ begin
 begin perform 1 from doers_private.member_access_credentials; raise exception 'Users read credentials'; exception when insufficient_privilege then null; end;
 begin perform public.member_access_check('a5100000-0000-4000-8000-000000000001','a5000000-0000-4000-8000-000000000001',repeat('a',43)); raise exception 'Users can run the check'; exception when insufficient_privilege then null; end;
end $$;
reset role;
-- Changes and a revoked credential take effect on the next question.
update public.memberships set role='viewer' where user_id='a5000000-0000-4000-8000-000000000001';
set local role anon;
do $$ begin
 if public.member_access_check('a5100000-0000-4000-8000-000000000001','a5000000-0000-4000-8000-000000000001',repeat('a',43)) <> 'viewer' then raise exception 'Role change ignored'; end if;
end $$;
reset role;
update doers_private.member_access_credentials set status='revoked' where label='fixture A';
set local role anon;
do $$ begin
 begin perform public.member_access_check('a5100000-0000-4000-8000-000000000001','a5000000-0000-4000-8000-000000000001',repeat('a',43)); raise exception 'Revoked credential accepted'; exception when insufficient_privilege then null; end;
end $$;
reset role;
rollback;
select 'member access: role, revocation, organization, credential and private table passed' as result;
