"""Describe only the public, delegated assistant API using the MCP tool schemas."""
from backend.assistant_mcp import READ_SCOPE, WRITE_SCOPE, persona_patch_schema, tool_catalog


def description(origin):
    catalog = {tool['name']: tool for tool in tool_catalog()}
    profile = '/assistant/v1/agents/{agent_id}/profiles/{profile}'
    operations = [
        ('/assistant/v1/agents', 'get', 'doers_list_agents'),
        (profile, 'get', 'doers_read_agent'), (profile, 'patch', 'doers_customize_agent'),
        (profile + '/routines', 'get', 'doers_list_routines'),
        (profile + '/routines/{routine_id}', 'patch', 'doers_update_routine'),
        (profile + '/whatsapp/access', 'get', 'doers_read_whatsapp_access'),
        (profile + '/whatsapp/access', 'put', 'doers_update_whatsapp_access'),
    ]
    paths = {}
    for path, method, name in operations:
        tool = catalog[name]
        schema = tool['inputSchema']['properties']
        operation = {
            'operationId': name, 'description': tool['description'],
            'security': [{'doersOAuth': [READ_SCOPE] if method == 'get' else [READ_SCOPE, WRITE_SCOPE]}],
            'parameters': [{'name': 'profile' if field == 'profile_id' else field, 'in': 'path',
                            'required': True, 'schema': spec}
                           for field, spec in schema.items() if field != 'changes'],
            'responses': {'200': {'description': 'Resultado autorizado da operação',
                                  'content': {'application/json': {'schema': {'type': 'object'}}}},
                          '401': {'description': 'Conecte sua conta Doers'},
                          '403': {'description': 'Acesso insuficiente para esta operação'}},
        }
        if 'changes' in schema:
            changes = schema['changes']
            if name == 'doers_customize_agent':
                operation['description'] += ' Perfis com acesso restrito aceitam SOUL ou aparência, um campo por alteração. Esses perfis admitem um limite maior para o SOUL.'
                changes = {'type': 'object', 'anyOf': [changes, persona_patch_schema()]}
            operation['requestBody'] = {'required': True, 'content': {'application/json': {'schema': changes}}}
        paths.setdefault(path, {})[method] = operation
    return {'openapi': '3.1.0', 'info': {'title': 'Doers · Gestão de agentes', 'version': '1.0'},
            'servers': [{'url': origin}], 'paths': paths, 'components': {'securitySchemes': {'doersOAuth': {
                'type': 'oauth2', 'description': 'Fluxo com PKCE S256. O recurso OAuth é ' + origin + '/mcp.',
                'flows': {'authorizationCode': {'authorizationUrl': origin+'/oauth/authorize',
                          'tokenUrl': origin+'/oauth/token', 'refreshUrl': origin+'/oauth/token',
                          'scopes': {READ_SCOPE: 'Consultar agentes autorizados', WRITE_SCOPE: 'Personalizar agentes autorizados'}}}
            }}}}
