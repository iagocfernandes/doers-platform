begin;

-- Microsoft Graph returns both forms for channels, including General.
create or replace function doers_private.valid_tool_destination(provider text, config jsonb)
returns boolean language sql immutable set search_path = ''
as $function$
  select coalesce(octet_length(config::text) <= 4096 and
    jsonb_typeof(config->'destination_id') = 'string' and case provider
    when 'notion' then
      config - array['destination_id', 'fields'] = '{}'::jsonb
      and config->>'destination_id' ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
      and case when jsonb_typeof(config->'fields') = 'object' then
        (config->'fields') ?& array['title', 'assignee', 'status', 'due_at', 'description']
        and (config->'fields') - array['title', 'assignee', 'status', 'due_at', 'description'] = '{}'::jsonb
        and (select count(distinct v) = 5 and bool_and(
          jsonb_typeof(v) = 'string' and char_length(v #>> '{}') between 1 and 120
          and (v #>> '{}') = btrim(v #>> '{}') and (v #>> '{}') !~ '[[:cntrl:]]')
          from jsonb_each(config->'fields') as field(k, v))
      else false end
    when 'clickup' then
      config - 'destination_id' = '{}'::jsonb and config->>'destination_id' ~ '^[0-9]{1,24}$'
    when 'slack' then
      config - array['destination_id', 'team_id'] = '{}'::jsonb
      and config->>'destination_id' ~ '^[CG][A-Z0-9]{2,31}$'
      and (not config ? 'team_id' or (jsonb_typeof(config->'team_id') = 'string' and config->>'team_id' ~ '^T[A-Z0-9]{2,31}$'))
    when 'microsoft_teams' then
      config - array['destination_id', 'team_id'] = '{}'::jsonb
      and config->>'destination_id' ~ '^19:[A-Za-z0-9_-]{1,96}@thread[.](tacv2|skype)$'
      and jsonb_typeof(config->'team_id') = 'string'
      and config->>'team_id' ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
    else false end, false);
$function$;

commit;
