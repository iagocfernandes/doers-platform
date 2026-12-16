"""Wire contract for the fixed, project-scoped Supabase MCP connection."""
import re
from urllib.parse import urlencode

from backend.operations import BrokerError

ISSUER = 'https://api.supabase.com'
AUTHORIZE_URL = ISSUER + '/v1/oauth/authorize'
MCP_URL = 'https://mcp.supabase.com/mcp'
READ_SCOPE = 'database:read'
PROJECT_REF = re.compile(r'[a-z0-9]{20}')
CALLBACK_PATH = '/integrations/supabase/callback'
SCOPE_KEYS = ('organization_id', 'agent_id', 'profile_id')
MAX_BODY = 4096
MAX_TABLES = 250
MAX_PROJECTS = 8
OPERATIONS = {
    'supabase_mcp_status': ('status', set(), {'project_ref'}),
    'supabase_mcp_authorize': ('authorize', {'project_ref'}, set()),
    'supabase_mcp_complete': ('complete', {'state', 'code'}, {'iss', 'project_ref'}),
    'supabase_mcp_disconnect': ('disconnect', set(), {'project_ref'}),
    'supabase_mcp_tables': ('tables', set(), {'project_ref'}),
}


def resource_url(project_ref):
    return MCP_URL + '?' + urlencode(dict(project_ref=project_ref, read_only='true', features='database'))


def valid_project_ref(value):
    return isinstance(value, str) and PROJECT_REF.fullmatch(value) is not None


def project_catalog(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_PROJECTS:
        raise ValueError('Invalid Supabase project list')
    refs, names = set(), set()
    projects = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'project_ref', 'name'}:
            raise ValueError('Invalid Supabase project')
        ref, name = row['project_ref'], row['name']
        if (not valid_project_ref(ref) or ref in refs or not isinstance(name, str) or
                not 1 <= len(name) <= 100 or name != name.strip() or
                any(ord(char) < 32 or ord(char) == 127 for char in name) or name.casefold() in names):
            raise ValueError('Invalid Supabase project identity')
        refs.add(ref)
        names.add(name.casefold())
        projects.append(dict(project_ref=ref, name=name))
    return projects


def validate_parameters(operation, parameters):
    _, required, optional = OPERATIONS[operation]
    if not isinstance(parameters, dict) or not required <= parameters.keys() <= required | optional:
        raise BrokerError('invalid_change', 400)
    if 'project_ref' in parameters and not valid_project_ref(parameters['project_ref']):
        raise BrokerError('supabase_mcp_invalid_project', 400)
    if operation == 'supabase_mcp_complete':
        for key, limit in (('state', 256), ('code', 2048)):
            value = parameters[key]
            if not isinstance(value, str) or not 1 <= len(value) <= limit or any(not 33 <= ord(char) <= 126 for char in value):
                raise BrokerError('invalid_change', 400)
        if 'iss' in parameters and parameters['iss'] != ISSUER:
            raise BrokerError('invalid_change', 400)


def unavailable(scope):
    return dict(zip(SCOPE_KEYS, scope), available=False, read_only=True, state='disconnected')
