begin;

-- Optional task defaults extend the previous destination shape.
create function doers_private.valid_tool_task_mapping(provider text, config jsonb)
returns boolean language sql immutable set search_path = ''
as $function$
  select
    (not config ? 'assignee_id' or (jsonb_typeof(config->'assignee_id') = 'string'
      and config->>'assignee_id' ~ case provider when 'notion' then
        '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$' else '^[1-9][0-9]{0,14}$' end))
    and case when not config ? 'status_map' then true
      when jsonb_typeof(config->'status_map') = 'object' and config->'status_map' <> '{}'::jsonb then
        (config->'status_map') - array['todo', 'in_progress', 'waiting', 'completed', 'cancelled'] = '{}'::jsonb
        and (select bool_and(jsonb_typeof(v) = 'string' and char_length(v #>> '{}') between 1 and 120
          and (v #>> '{}') = btrim(v #>> '{}') and (v #>> '{}') !~ '[[:cntrl:]]')
          from jsonb_each(config->'status_map') as mapping(k, v))
      else false end;
$function$;

revoke all on function doers_private.valid_tool_task_mapping(text, jsonb) from public, anon, authenticated;
create or replace function doers_private.valid_tool_destination(provider text, config jsonb)
returns boolean language sql immutable set search_path = ''
as $function$
  select coalesce(octet_length(config::text) <= 4096 and
    jsonb_typeof(config->'destination_id') = 'string' and case provider
    when 'notion' then
      config - array['destination_id', 'fields', 'assignee_id', 'status_map'] = '{}'::jsonb
      and doers_private.valid_tool_task_mapping(provider, config)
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
      config - array['destination_id', 'assignee_id', 'status_map'] = '{}'::jsonb
      and config->>'destination_id' ~ '^[0-9]{1,24}$'
      and doers_private.valid_tool_task_mapping(provider, config)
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
