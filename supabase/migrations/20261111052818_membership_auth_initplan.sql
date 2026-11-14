-- Keep auth function results as scalar initplans before extracting claims.
alter policy membership_self_read on public.memberships using (user_id = (select auth.uid()) and status = 'active' and (((select auth.jwt()) ->> 'is_anonymous') is distinct from 'true'));
