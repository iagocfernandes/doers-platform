-- Administrative connection; every fixture and change rolls back.
begin;
insert into auth.users(id,email,raw_user_meta_data) values
 ('a6000000-0000-4000-8000-000000000001','owner@example.invalid','{"full_name":"Dona"}'),
 ('a6000000-0000-4000-8000-000000000002','operator@example.invalid','{}'),
 ('a6000000-0000-4000-8000-000000000003','viewer@example.invalid','{}'),
 ('a6000000-0000-4000-8000-000000000004','outside@example.invalid','{}'),
 ('a6000000-0000-4000-8000-000000000005','second-owner@example.invalid','{}');
insert into public.organizations(id,name,slug) values
 ('a6100000-0000-4000-8000-000000000001','People fixture A','people-fixture-a'),
 ('a6100000-0000-4000-8000-000000000002','People fixture B','people-fixture-b');
insert into public.memberships(organization_id,user_id,role) values
 ('a6100000-0000-4000-8000-000000000001','a6000000-0000-4000-8000-000000000001','owner'),
 ('a6100000-0000-4000-8000-000000000001','a6000000-0000-4000-8000-000000000002','operator'),
 ('a6100000-0000-4000-8000-000000000001','a6000000-0000-4000-8000-000000000003','viewer'),
 ('a6100000-0000-4000-8000-000000000001','a6000000-0000-4000-8000-000000000005','owner'),
 ('a6100000-0000-4000-8000-000000000002','a6000000-0000-4000-8000-000000000004','operator'),
 ('a6100000-0000-4000-8000-000000000002','a6000000-0000-4000-8000-000000000002','operator');
insert into public.agents(organization_id,name) values ('a6100000-0000-4000-8000-000000000001','Agente');

create function pg_temp.act_as(person int, anonymous boolean default false) returns void language sql as $$
  select set_config('request.jwt.claim.sub', 'a6000000-0000-4000-8000-00000000000'||person, true),
         set_config('request.jwt.claims', json_build_object('sub','a6000000-0000-4000-8000-00000000000'||person,'role','authenticated','is_anonymous',anonymous)::text, true);
$$;
create function pg_temp.change(person int, was text, was_status text, role text, status text, org int default 1) returns text language sql as $$
  select public.organization_person_change(('a6100000-0000-4000-8000-00000000000'||org)::uuid, ('a6000000-0000-4000-8000-00000000000'||person)::uuid, was, was_status, role, status);
$$;
create function pg_temp.refused(command text) returns void language plpgsql as $$
begin
  begin execute command; exception when insufficient_privilege then return; end;
  raise exception 'Not refused: %', command;
end $$;

set local role authenticated;
-- Only an active owner of that organization, with a registered account.
do $$ declare person int; begin
 foreach person in array array[2,3,4] loop
  perform pg_temp.act_as(person);
  perform pg_temp.refused('select * from public.organization_people(''a6100000-0000-4000-8000-000000000001'')');
  perform pg_temp.refused('select pg_temp.change(3,''viewer'',''active'',''operator'',''active'')');
 end loop;
 perform pg_temp.act_as(1, true);
 perform pg_temp.refused('select * from public.organization_people(''a6100000-0000-4000-8000-000000000001'')');
 perform pg_temp.refused('select pg_temp.change(2,''operator'',''active'',''operator'',''revoked'')');
 perform pg_temp.act_as(1);
 perform pg_temp.refused('select * from public.organization_people(''a6100000-0000-4000-8000-000000000002'')');
 perform pg_temp.refused('select pg_temp.change(4,''operator'',''active'',''operator'',''revoked'',2)');
 perform pg_temp.refused('update public.memberships set status=''revoked''');
 perform pg_temp.refused('select 1 from doers_private.membership_changes');
end $$;

do $$ declare org uuid := 'a6100000-0000-4000-8000-000000000001'; seen int; begin
 perform pg_temp.act_as(1);
 if (select count(*) from public.organization_people(org)) <> 4 then raise exception 'People list failed'; end if;
 if not exists(select 1 from public.organization_people(org) where name='Dona' and email='owner@example.invalid' and changed_at is null) then raise exception 'Identity failed'; end if;
 -- Owners, themselves included, are out of reach.
 if pg_temp.change(1,'owner','active','operator','active') <> 'protected' or pg_temp.change(5,'owner','active','viewer','revoked') <> 'protected' then raise exception 'Owner changed'; end if;
 if pg_temp.change(4,'operator','active','operator','revoked') <> 'missing' then raise exception 'Outsider changed'; end if;
 begin perform pg_temp.change(2,'operator','active','owner','active'); raise exception 'Owner created'; exception when invalid_parameter_value then null; end;
 begin perform pg_temp.change(2,'operator','active','operator',null); raise exception 'Empty status accepted'; exception when invalid_parameter_value then null; end;
 -- A stale screen does not win; repeating a done change is harmless.
 if pg_temp.change(2,'viewer','active','operator','revoked') <> 'conflict' then raise exception 'Stale change accepted'; end if;
 perform pg_temp.act_as(2);
 select count(*) into seen from public.agents where organization_id=org; if seen <> 1 then raise exception 'Member had no access'; end if;
 perform pg_temp.act_as(1);
 if pg_temp.change(2,'operator','active','operator','revoked') <> 'changed' or pg_temp.change(2,'operator','active','operator','revoked') <> 'unchanged' then raise exception 'Removal failed'; end if;
 if not exists(select 1 from public.organization_people(org) where email='operator@example.invalid' and status='revoked' and changed_by_you and changed_at is not null) then raise exception 'Removal not shown'; end if;
 -- The same session stops at once, only in this organization; agents and colleagues stay.
 perform pg_temp.act_as(2);
 if exists(select 1 from public.agents where organization_id=org) or exists(select 1 from public.organizations where id=org) then raise exception 'Old session still reads'; end if;
 if not exists(select 1 from public.organizations where id='a6100000-0000-4000-8000-000000000002') then raise exception 'Other organization lost'; end if;
 perform pg_temp.act_as(3);
 select count(*) into seen from public.agents where organization_id=org; if seen <> 1 then raise exception 'Colleague affected'; end if;
 perform pg_temp.act_as(5);
 if not exists(select 1 from public.organization_people(org) where status='revoked' and not changed_by_you) then raise exception 'Author failed'; end if;
 if pg_temp.change(2,'operator','revoked','viewer','active') <> 'changed' then raise exception 'Access not given back'; end if;
 perform pg_temp.act_as(2);
 if not exists(select 1 from public.agents where organization_id=org) then raise exception 'Returned person has no access'; end if;
end $$;
reset role;
do $$ begin
 if (select count(*) from doers_private.membership_changes) <> 2 then raise exception 'Record of changes failed'; end if;
end $$;
set local role anon;
do $$ begin
 perform pg_temp.refused('select * from public.organization_people(''a6100000-0000-4000-8000-000000000001'')');
 perform pg_temp.refused('select pg_temp.change(2,''viewer'',''active'',''viewer'',''revoked'')');
end $$;
reset role;
rollback;
select 'organization people: owner only, stale screen, protected owners, old session, colleagues and record passed' as result;
