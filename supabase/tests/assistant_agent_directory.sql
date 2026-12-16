-- Temporary fixtures only. All changes roll back.
begin;
insert into auth.users(id) values ('a9000000-0000-4000-8000-000000000001');
insert into public.organizations(id,name,slug) values
 ('a9000000-0000-4000-8000-000000000002','Directory test','assistant-test-directory');
insert into public.memberships(organization_id,user_id,role,status) values
 ('a9000000-0000-4000-8000-000000000002','a9000000-0000-4000-8000-000000000001','operator','active');
insert into public.agents(organization_id,name) values ('a9000000-0000-4000-8000-000000000002','Directory test agent');
set local role authenticated;
select set_config('request.jwt.claim.sub','a9000000-0000-4000-8000-000000000001',true);
do $$begin
    assert public.assistant_bind_directory('a9000000-0000-4000-8000-000000000002',encode(sha256(convert_to(repeat('a',64),'UTF8')),'hex'));
end$$;
set local role anon;
do $$declare org uuid='a9000000-0000-4000-8000-000000000002'; actor uuid='a9000000-0000-4000-8000-000000000001'; d jsonb;
begin
    d:=public.assistant_lookup_directory(org,actor,repeat('a',64));
    assert d->>'role'='operator' and d#>>'{agents,0,name}'='Directory test agent';
    assert public.assistant_lookup_directory(org,actor,repeat('b',64)) is null;
    assert public.assistant_lookup_directory(actor,org,repeat('a',64)) is null;
    assert not has_table_privilege('anon','doers_assistant_private.directory_keys','select');
    assert not has_function_privilege('anon','public.assistant_bind_directory(uuid,text)','execute');
end$$;
reset role;
update public.memberships set status='revoked' where user_id='a9000000-0000-4000-8000-000000000001';
set local role anon;
do $$begin
    assert public.assistant_lookup_directory('a9000000-0000-4000-8000-000000000002','a9000000-0000-4000-8000-000000000001',repeat('a',64)) is null;
end$$;
rollback;
