-- Isolated Supabase database only, after migrations. Rolls all fixtures back.
-- psql -v ON_ERROR_STOP=1 -f supabase/tests/organization_name.sql
begin;
insert into auth.users(id) values
 ('f0000000-0000-0000-0000-000000000001'),
 ('f0000000-0000-0000-0000-000000000002'),
 ('f0000000-0000-0000-0000-000000000003');
insert into public.organizations(id,name,slug) values
 ('f1000000-0000-0000-0000-000000000001','Original','rename-test-a'),
 ('f1000000-0000-0000-0000-000000000002','Other','rename-test-b');
insert into public.memberships(organization_id,user_id,role) values
 ('f1000000-0000-0000-0000-000000000001','f0000000-0000-0000-0000-000000000001','owner'),
 ('f1000000-0000-0000-0000-000000000001','f0000000-0000-0000-0000-000000000002','operator'),
 ('f1000000-0000-0000-0000-000000000001','f0000000-0000-0000-0000-000000000003','viewer');
set local role authenticated;
select set_config('request.jwt.claims','{"sub":"f0000000-0000-0000-0000-000000000001","role":"authenticated"}',true);
select set_config('request.jwt.claim.sub','f0000000-0000-0000-0000-000000000001',true);
do $$ declare changed int; begin
 update public.organizations set name='New' where id='f1000000-0000-0000-0000-000000000001';
 get diagnostics changed = row_count;
 if changed <> 1 then raise exception 'Owner update denied'; end if;
 update public.organizations set name='Forged' where id='f1000000-0000-0000-0000-000000000002';
 get diagnostics changed = row_count;
 if changed <> 0 then raise exception 'Other tenant update allowed'; end if;
 begin
  update public.organizations set slug='forged' where id='f1000000-0000-0000-0000-000000000001';
  raise exception 'Slug update allowed';
 exception when insufficient_privilege then null; end;
 begin
  update public.organizations set id='f1000000-0000-0000-0000-000000000003' where id='f1000000-0000-0000-0000-000000000001';
  raise exception 'ID update allowed';
 exception when insufficient_privilege then null; end;
 begin
  update public.organizations set name='   ' where id='f1000000-0000-0000-0000-000000000001';
  raise exception 'Blank name allowed';
 exception when check_violation then null; end;
end $$;
select set_config('request.jwt.claims','{"sub":"f0000000-0000-0000-0000-000000000002","role":"authenticated"}',true);
select set_config('request.jwt.claim.sub','f0000000-0000-0000-0000-000000000002',true);
do $$ declare changed int; begin
 update public.organizations set name='Forged' where id='f1000000-0000-0000-0000-000000000001';
 get diagnostics changed = row_count;
 if changed <> 0 then raise exception 'Operator update allowed'; end if;
end $$;
select set_config('request.jwt.claims','{"sub":"f0000000-0000-0000-0000-000000000003","role":"authenticated","user_metadata":{"role":"owner"}}',true);
select set_config('request.jwt.claim.sub','f0000000-0000-0000-0000-000000000003',true);
do $$ declare changed int; begin
 update public.organizations set name='Forged' where id='f1000000-0000-0000-0000-000000000001';
 get diagnostics changed = row_count;
 if changed <> 0 then raise exception 'Viewer update allowed'; end if;
end $$;
reset role;
update public.memberships set status='revoked' where user_id='f0000000-0000-0000-0000-000000000001';
set local role authenticated;
select set_config('request.jwt.claims','{"sub":"f0000000-0000-0000-0000-000000000001","role":"authenticated"}',true);
select set_config('request.jwt.claim.sub','f0000000-0000-0000-0000-000000000001',true);
do $$ declare changed int; begin
 update public.organizations set name='Forged' where id='f1000000-0000-0000-0000-000000000001';
 get diagnostics changed = row_count;
 if changed <> 0 then raise exception 'Revoked owner update allowed'; end if;
end $$;
reset role;
rollback;
