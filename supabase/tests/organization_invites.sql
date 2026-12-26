-- Administrative connection; every fixture and change rolls back.
begin;
insert into auth.users(id,email,raw_user_meta_data) values
 ('a7000000-0000-4000-8000-000000000001','owner@example.invalid','{}'),
 ('a7000000-0000-4000-8000-000000000002','operator@example.invalid','{}'),
 ('a7000000-0000-4000-8000-000000000003','Invited@example.invalid','{}'),
 ('a7000000-0000-4000-8000-000000000004','other@example.invalid','{}'),
 ('a7000000-0000-4000-8000-000000000005','removed@example.invalid','{}'),
 ('a7000000-0000-4000-8000-000000000006','second-owner@example.invalid','{}');
insert into public.organizations(id,name,slug) values
 ('a7100000-0000-4000-8000-000000000001','Invite fixture A','invite-fixture-a'),
 ('a7100000-0000-4000-8000-000000000002','Invite fixture B','invite-fixture-b');
insert into public.memberships(organization_id,user_id,role,status) values
 ('a7100000-0000-4000-8000-000000000001','a7000000-0000-4000-8000-000000000001','owner','active'),
 ('a7100000-0000-4000-8000-000000000001','a7000000-0000-4000-8000-000000000006','owner','active'),
 ('a7100000-0000-4000-8000-000000000001','a7000000-0000-4000-8000-000000000002','operator','active'),
 ('a7100000-0000-4000-8000-000000000001','a7000000-0000-4000-8000-000000000005','operator','revoked'),
 ('a7100000-0000-4000-8000-000000000002','a7000000-0000-4000-8000-000000000004','owner','active');
create temp table before_invites as select * from public.memberships;

create function pg_temp.act_as(person int, anonymous boolean default false) returns void language sql as $$
  select set_config('request.jwt.claim.sub', 'a7000000-0000-4000-8000-00000000000'||person, true),
         set_config('request.jwt.claims', json_build_object('sub','a7000000-0000-4000-8000-00000000000'||person,'role','authenticated','is_anonymous',anonymous)::text, true);
$$;
create function pg_temp.org(n int default 1) returns uuid language sql as $$ select ('a7100000-0000-4000-8000-00000000000'||n)::uuid $$;
create function pg_temp.refused(command text) returns void language plpgsql as $$
begin
  begin execute command; exception when insufficient_privilege then return; end;
  raise exception 'Not refused: %', command;
end $$;
create function pg_temp.expect(ok boolean, message text) returns void language plpgsql as $$
begin if ok is not true then raise exception '%', message; end if; end $$;
create function pg_temp.hook(email text, proof text) returns boolean language sql as $$
  select not (public.hook_invited_signup(jsonb_build_object('user', jsonb_build_object('email', email,
    'user_metadata', jsonb_build_object('invite_proof', proof)))) ? 'error') $$;
create function pg_temp.digest(token text) returns text language sql as $$ select encode(sha256(convert_to(token,'UTF8')),'hex') $$;

set local role authenticated;
-- Only an active owner of that organization, with a registered account.
do $$ declare person int; begin
 foreach person in array array[2,3,4,5] loop
  perform pg_temp.act_as(person);
  perform pg_temp.refused('select * from public.organization_invites(pg_temp.org())');
  perform pg_temp.refused('select * from public.organization_invite_create(pg_temp.org(),''x@example.invalid'',''viewer'')');
  perform pg_temp.refused('select public.organization_invite_cancel(pg_temp.org(),gen_random_uuid())');
 end loop;
 perform pg_temp.act_as(1, true);
 perform pg_temp.refused('select * from public.organization_invite_create(pg_temp.org(),''x@example.invalid'',''viewer'')');
 perform pg_temp.refused('select * from public.organization_invite_accept(repeat(''a'',64))');
 perform pg_temp.act_as(1);
 perform pg_temp.refused('select * from public.organization_invite_create(pg_temp.org(2),''x@example.invalid'',''viewer'')');
 perform pg_temp.refused('select 1 from doers_private.organization_invites');
 perform pg_temp.refused('select doers_private.open_invite(repeat(''a'',64))');
 perform pg_temp.refused('select public.hook_invited_signup(''{}'')');
 perform pg_temp.refused('insert into public.memberships(organization_id,user_id,role) values (pg_temp.org(),''a7000000-0000-4000-8000-000000000003'',''operator'')');
end $$;

do $$ declare made record; first_token text; second_token text; got record; invite uuid; bad text; begin
 perform pg_temp.act_as(1);
 foreach bad in array array['no-at','a@b','a b@example.invalid',''] loop
  begin perform public.organization_invite_create(pg_temp.org(),bad,'viewer'); raise exception 'Bad e-mail accepted: %', bad; exception when invalid_parameter_value then null; end;
 end loop;
 begin perform public.organization_invite_create(pg_temp.org(),'x@example.invalid','owner'); raise exception 'Owner invited'; exception when invalid_parameter_value then null; end;
 select * into made from public.organization_invite_create(pg_temp.org(),'OPERATOR@example.invalid','viewer');
 perform pg_temp.expect(made.outcome='member' and made.token is null,'Member invited again');
 select * into made from public.organization_invite_create(pg_temp.org(),'removed@example.invalid','viewer');
 perform pg_temp.expect(made.outcome='removed' and made.token is null,'Removed person invited');
 select * into made from public.organization_invite_create(pg_temp.org(),' invited@Example.invalid ','viewer'); first_token:=made.token;
 perform pg_temp.expect(made.outcome='created' and first_token ~ '^[0-9a-f]{64}$','Invite not created');
 -- A new link for the same person replaces the open one.
 select * into made from public.organization_invite_create(pg_temp.org(),'invited@example.invalid','operator'); second_token:=made.token;
 perform pg_temp.expect((select count(*)=1 and bool_and(i.role='operator' and not i.expired) from public.organization_invites(pg_temp.org()) i),'Open list failed');
 perform pg_temp.expect(not exists(select 1 from public.organization_invite_preview(first_token)),'Replaced link still open');
 select * into got from public.organization_invite_preview(second_token);
 perform pg_temp.expect(got.organization_name='Invite fixture A' and got.email='invited@example.invalid' and got.role='operator','Preview failed');
 -- Someone else with the link does not get in, nor consumes it.
 perform pg_temp.act_as(4);
 select * into got from public.organization_invite_accept(second_token);
 perform pg_temp.expect(got.outcome='other_account' and got.organization_id is null,'Other account accepted');
 perform pg_temp.act_as(3);
 perform pg_temp.expect((select outcome='invalid' from public.organization_invite_accept(first_token)),'Replaced link accepted');
 perform pg_temp.expect((select outcome='invalid' from public.organization_invite_accept('x')),'Malformed link accepted');
 perform pg_temp.expect((select outcome='invalid' from public.organization_invite_accept(null)),'Empty link accepted');
 perform pg_temp.expect(not exists(select 1 from public.organizations),'Access before accepting');
 select * into got from public.organization_invite_accept(second_token);
 perform pg_temp.expect(got.outcome='accepted' and got.organization_id=pg_temp.org(),'Accept failed');
 perform pg_temp.expect((select role='operator' from public.memberships),'Wrong role');
 perform pg_temp.expect((select count(*)=1 from public.organizations),'Wrong organizations');
 perform pg_temp.expect((select outcome='accepted' from public.organization_invite_accept(second_token)),'Repeat by the same person refused');
 perform pg_temp.expect(not exists(select 1 from public.organization_invite_preview(second_token)),'Used link still open');
 -- After a removal, the used link does not bring the person back.
 perform pg_temp.act_as(1);
 perform pg_temp.expect(public.organization_person_change(pg_temp.org(),'a7000000-0000-4000-8000-000000000003','operator','active','operator','revoked')='changed','Removal failed');
 perform pg_temp.act_as(3);
 perform pg_temp.expect((select outcome='invalid' from public.organization_invite_accept(second_token)),'Used link gave access back');
 -- Cancelled.
 perform pg_temp.act_as(1);
 select * into made from public.organization_invite_create(pg_temp.org(),'other@example.invalid','viewer');
 select id into invite from public.organization_invites(pg_temp.org());
 perform pg_temp.act_as(4);
 perform pg_temp.expect(public.organization_invite_cancel(pg_temp.org(2),invite)='missing','Invite of another organization cancelled');
 perform pg_temp.act_as(1);
 perform pg_temp.expect(public.organization_invite_cancel(pg_temp.org(),invite)='cancelled' and public.organization_invite_cancel(pg_temp.org(),invite)='cancelled','Cancel failed');
 perform pg_temp.act_as(4);
 perform pg_temp.expect((select outcome='invalid' from public.organization_invite_accept(made.token)),'Cancelled link accepted');
 perform pg_temp.act_as(6);
 select token into second_token from public.organization_invite_create(pg_temp.org(),'other@example.invalid','viewer');
 perform set_config('test.token', second_token, true);
end $$;
reset role;

-- The hook answers only for an open invite, to the invited e-mail, with the proof.
do $$ declare token text := current_setting('test.token'); begin
 perform pg_temp.expect(pg_temp.hook('Other@example.invalid',pg_temp.digest(token)),'Invited signup refused');
 perform pg_temp.expect(not pg_temp.hook('other@example.invalid',null) and not pg_temp.hook('other@example.invalid',token)
  and not pg_temp.hook('stranger@example.invalid',pg_temp.digest(token)) and not pg_temp.hook(null,null),'Signup without invite allowed');
 perform pg_temp.expect(public.hook_invited_signup('{}') ? 'error','Empty event allowed');
 -- The link dies with the ownership of who made it, and with time.
 update public.memberships set status='revoked' where user_id='a7000000-0000-4000-8000-000000000006';
 perform pg_temp.expect(not exists(select 1 from public.organization_invite_preview(token)) and not pg_temp.hook('other@example.invalid',pg_temp.digest(token)),'Link outlived its author');
 perform pg_temp.act_as(4);
 perform pg_temp.expect((select outcome='invalid' from doers_private.organization_invite_accept(token)),'Link of a former owner accepted');
 update public.memberships set status='active' where user_id='a7000000-0000-4000-8000-000000000006';
 perform pg_temp.expect(exists(select 1 from public.organization_invite_preview(token)),'Control failed');
 -- An open link does not undo a removal made meanwhile, and a cancelled one opens no account.
 insert into public.memberships(organization_id,user_id,role,status) values (pg_temp.org(),'a7000000-0000-4000-8000-000000000004','viewer','revoked');
 perform pg_temp.expect((select outcome='invalid' from doers_private.organization_invite_accept(token)) and exists(select 1 from public.memberships where organization_id=pg_temp.org() and user_id='a7000000-0000-4000-8000-000000000004' and status='revoked'),'Open link undid a removal');
 update doers_private.organization_invites set cancelled_at=now() where token_sha256=sha256(convert_to(token,'UTF8'));
 perform pg_temp.expect(not pg_temp.hook('other@example.invalid',pg_temp.digest(token)),'Cancelled link opened an account');
 update doers_private.organization_invites set cancelled_at=null where token_sha256=sha256(convert_to(token,'UTF8'));
 update doers_private.organization_invites set expires_at=now() where accepted_at is null and cancelled_at is null;
 perform pg_temp.expect(not exists(select 1 from public.organization_invite_preview(token)) and not pg_temp.hook('other@example.invalid',pg_temp.digest(token)),'Expired link open');
 perform pg_temp.expect((select outcome='invalid' from doers_private.organization_invite_accept(token)),'Expired link accepted');
 perform pg_temp.act_as(1);
 perform pg_temp.expect((select bool_and(expired) from doers_private.organization_invites(pg_temp.org())),'Expired invite hidden');
 -- The link itself is nowhere in the table, and nobody else's access moved.
 perform pg_temp.expect(not exists(select 1 from doers_private.organization_invites i where i::text like '%'||token||'%'),'Link stored');
 perform pg_temp.expect(not exists(select * from before_invites except select * from public.memberships),'Existing access changed');
end $$;
set local role anon;
do $$ begin
 perform pg_temp.expect(not exists(select 1 from public.organization_invite_preview(repeat('a',64))) and not exists(select 1 from public.organization_invite_preview(null)),'Guess answered');
 perform pg_temp.refused('select * from public.organization_invites(pg_temp.org())');
 perform pg_temp.refused('select * from public.organization_invite_create(pg_temp.org(),''x@example.invalid'',''viewer'')');
 perform pg_temp.refused('select * from public.organization_invite_accept(repeat(''a'',64))');
 perform pg_temp.refused('select public.hook_invited_signup(''{}'')');
end $$;
reset role;
set local role supabase_auth_admin;
do $$ begin
 if not (public.hook_invited_signup('{"user":{"email":"x@example.invalid"}}') ? 'error') then raise exception 'Hook failed for Auth'; end if;
end $$;
reset role;
rollback;
select 'organization invites: owner only, one-time link, right account, no way back, hook and existing access passed' as result;
