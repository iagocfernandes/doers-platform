-- Isolated database only; all fixtures are rolled back.
begin;
insert into auth.users(id) values ('e0000000-0000-0000-0000-000000000001'), ('e0000000-0000-0000-0000-000000000002');
insert into public.organizations(id,name,slug) values ('e1000000-0000-0000-0000-000000000001','Logo test','logo-test');
insert into public.memberships(organization_id,user_id,role) values
 ('e1000000-0000-0000-0000-000000000001','e0000000-0000-0000-0000-000000000001','owner'),
 ('e1000000-0000-0000-0000-000000000001','e0000000-0000-0000-0000-000000000002','operator');
set local role authenticated;
select set_config('request.jwt.claim.sub','e0000000-0000-0000-0000-000000000001',true);
select set_config('request.jwt.claims','{"sub":"e0000000-0000-0000-0000-000000000001","role":"authenticated"}',true);
do $$ declare v1 uuid; v2 uuid; begin
 update public.organizations set logo_data_url='data:image/png;base64,iVBORw0KGgo=' where id='e1000000-0000-0000-0000-000000000001' returning logo_version into v1;
 update public.organizations set logo_data_url=null where id='e1000000-0000-0000-0000-000000000001' returning logo_version into v2;
 if v1 is null or v2 is null or v1 = v2 then raise exception 'Logo version not renewed'; end if;
 begin
  update public.organizations set logo_data_url='https://example.com/a.png' where id='e1000000-0000-0000-0000-000000000001';
  raise exception 'Invalid logo allowed';
 exception when check_violation then null; end;
end $$;
select set_config('request.jwt.claim.sub','e0000000-0000-0000-0000-000000000002',true);
select set_config('request.jwt.claims','{"sub":"e0000000-0000-0000-0000-000000000002","role":"authenticated"}',true);
do $$ declare changed int; begin
 update public.organizations set logo_data_url=null where id='e1000000-0000-0000-0000-000000000001';
 get diagnostics changed = row_count;
 if changed <> 0 then raise exception 'Operator update allowed'; end if;
end $$;
reset role;
rollback;
