"""Single-binding hosted consent and fixed actions without a native agent home."""
import argparse
import json
import os
import stat

from backend.integration_capabilities import OPERATIONS as CAPABILITY_OPERATIONS
from backend.clickup_destination_configuration import OPERATIONS as CLICKUP_DESTINATION_OPERATIONS
from backend.notion_destination_configuration import OPERATIONS as NOTION_DESTINATION_OPERATIONS
from backend.integration_configuration_service import (
    DisabledBridge, agent_binding_control_sources, private_database, private_directory, private_path,
)
from backend.operations import BrokerError, OperationClient
from backend.supabase_mcp_contract import (
    OPERATIONS as SUPABASE_MCP_OPERATIONS, SCOPE_KEYS, project_catalog, unavailable, validate_parameters,
)
from backend.tenant_integration_broker import (
    HostedIntegrationService, ProfileInventory, canonical_uuid,
)

from backend.whatsapp_integration_ingress import (
    WHATSAPP_PRIVATE, relay_settings, serve_guided, validate_whatsapp_read,
)

MAX_BINDING_BYTES = 16384
GUIDED_OPERATIONS = frozenset(('integration_status', 'integration_catalog',
                               'composio_connect', 'composio_disconnect',
                               'integration_read_tools', 'integration_read_execute')) | CAPABILITY_OPERATIONS | NOTION_DESTINATION_OPERATIONS
GUIDED_OPERATIONS |= CLICKUP_DESTINATION_OPERATIONS


def checked_binding(value):
    if (not isinstance(value, dict) or
            not {'organization_id', 'agent_id', 'profile_id'} <= set(value) or
            set(value) - {'organization_id', 'agent_id', 'profile_id', 'composio', 'supabase_projects',
                          'profiles', 'profile_control_socket'} or
            value['profile_id'] != 'default'):
        raise ValueError('Invalid guided integration binding')
    try:
        canonical_uuid(value['organization_id'])
        canonical_uuid(value['agent_id'])
    except BrokerError:
        raise ValueError('Invalid guided integration identity') from None
    config = value.get('composio', {})
    if not isinstance(config, dict) or set(config) - {
            'auth_configs', 'callback_url', 'clickup_lists', 'notion_sources', 'slack_executors'}:
        raise ValueError('Invalid guided integration configuration')
    lists = config.get('clickup_lists', {})
    import re
    if (not isinstance(lists, dict) or len(lists) > 100 or any(
            not isinstance(profile, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', profile) or
            not isinstance(ids, list) or len(ids) > 100 or
            any(not isinstance(item, str) or not re.fullmatch(r'[0-9]{1,24}', item) for item in ids) or
            len(set(ids)) != len(ids)
            for profile, ids in lists.items())):
        raise ValueError('Invalid ClickUp list policy')
    sources = config.get('notion_sources', {})
    from uuid import UUID
    def canonical_source(item):
        try:
            return isinstance(item, str) and str(UUID(item)) == item
        except ValueError:
            return False
    if (not isinstance(sources, dict) or len(sources) > 100 or any(
            not isinstance(profile, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', profile) or
            not isinstance(ids, list) or len(ids) > 100 or
            any(not canonical_source(item) for item in ids) or len(set(ids)) != len(ids)
            for profile, ids in sources.items())):
        raise ValueError('Invalid Notion source policy')
    executors = config.get('slack_executors', {})
    from backend.integration_capabilities import ACCOUNT_REF
    if (not isinstance(executors, dict) or len(executors) > 100 or any(
            not isinstance(profile, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', profile)
            or not isinstance(executor, dict) or set(executor) != {'enabled', 'account_ref'}
            or type(executor['enabled']) is not bool
            or not isinstance(executor['account_ref'], str) or not ACCOUNT_REF.fullmatch(executor['account_ref'])
            for profile, executor in executors.items())):
        raise ValueError('Invalid Slack executor policy')
    if 'supabase_projects' in value:
        project_catalog(value['supabase_projects'])
    profiles = value.get('profiles', ['default'])
    ProfileInventory((value['organization_id'], value['agent_id']), profiles)
    control_socket = value.get('profile_control_socket')
    if control_socket is not None:
        path = private_path(control_socket)
        if len(control_socket) > 107 or path.name != 'broker.sock':
            raise ValueError('Invalid profile control socket')
    return value


def load_binding(value):
    descriptor = os.open(private_path(value), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > MAX_BINDING_BYTES:
            raise ValueError('Invalid guided integration binding file')
        with os.fdopen(descriptor, 'rb', closefd=False) as stream:
            raw = stream.read(MAX_BINDING_BYTES + 1)
        if len(raw) > MAX_BINDING_BYTES:
            raise ValueError('Invalid guided integration binding file')
        return checked_binding(json.loads(raw))
    finally:
        os.close(descriptor)


class GuidedIntegrationService:
    def __init__(self, binding, data_directory, *, api_key='', transport=None, supabase_redirect_uri=None,
                 profile_source=None, agent_bindings_file='', approval_database=None):
        binding = checked_binding(binding)
        if not isinstance(api_key, str) or len(api_key) > 4096 or any(c.isspace() for c in api_key):
            raise ValueError('Invalid guided integration service credential')
        directory = private_directory(data_directory)
        config = binding.get('composio', {})
        identity = (binding['organization_id'], binding['agent_id'])
        if profile_source is None and binding.get('profile_control_socket'):
            profile_source = OperationClient(binding['profile_control_socket'])
        if profile_source is None:
            control_sources = agent_binding_control_sources(agent_bindings_file)
            control_socket = control_sources.control_socket(*identity) if control_sources is not None else None
            profile_source = OperationClient(control_socket) if control_socket else None
        inventory = ProfileInventory(identity, binding.get('profiles', ['default']), profile_source)
        self.hosted = HostedIntegrationService(binding, private_database(directory / 'commands.sqlite'),
            private_database(directory / 'composio.sqlite'), DisabledBridge(), inventory,
            api_key=api_key, auth_configs=config.get('auth_configs'),
            callback_url=config.get('callback_url'), transport=transport,
            approval_database=private_path(approval_database) if approval_database else None,
            clickup_lists=config.get('clickup_lists', {}),
            notion_sources=config.get('notion_sources', {}),
            slack_executors=config.get('slack_executors', {}))
        self.composio, self.broker = self.hosted.composio, self.hosted.broker
        self.supabase_mcp = None
        self.supabase_projects = binding.get('supabase_projects')
        try:
            if supabase_redirect_uri:
                from backend.supabase_mcp import SupabaseMCP
                projects = {row['project_ref']: row['name'] for row in self.supabase_projects or ()}
                self.supabase_mcp = SupabaseMCP(directory / 'supabase-mcp', self.composio.scope,
                                               supabase_redirect_uri, projects=projects or None)
        except Exception:
            if self.supabase_mcp:
                self.supabase_mcp.close()
            self.hosted.close()
            raise

    def request(self, operation, organization_id, agent_id, profile_id=None, actor_id=None,
                idempotency_key=None, **kwargs):
        if kwargs.get('context') == WHATSAPP_PRIVATE:
            raise BrokerError('integration_access_denied', 403)
        # Check identity before even reporting which operations this service supports.
        if (organization_id, agent_id) != self.hosted.identity:
            raise BrokerError('not_found', 404)
        canonical_uuid(actor_id)
        if not isinstance(operation, str):
            raise BrokerError('invalid_change', 400)
        if operation in SUPABASE_MCP_OPERATIONS:
            profile_id = self.hosted.inventory.require(profile_id)
            if profile_id != 'default':
                raise BrokerError('supabase_mcp_unavailable', 503)
            if idempotency_key is not None:
                raise BrokerError('invalid_change', 400)
            validate_parameters(operation, kwargs)
            if self.supabase_mcp is None:
                if operation == 'supabase_mcp_status':
                    return unavailable(self.composio.scope)
                raise BrokerError('supabase_mcp_unavailable', 503)
            method, _, _ = SUPABASE_MCP_OPERATIONS[operation]
            if method == 'status' and not kwargs and self.supabase_projects is not None:
                result = dict(state='disconnected', projects=project_catalog(self.supabase_projects))
            else:
                result = getattr(self.supabase_mcp, method)(actor_id, **kwargs)
                if 'project_ref' in kwargs and result.get('state') == 'disconnected':
                    result = dict(result, project_ref=kwargs['project_ref'])
            return dict(result, **dict(zip(SCOPE_KEYS, self.composio.scope)), available=True, read_only=True)
        if operation not in GUIDED_OPERATIONS:
            if operation in ('whatsapp_connect', 'whatsapp_disconnect'):
                raise BrokerError('integration_not_configured', 503)
            raise BrokerError('invalid_change', 400)
        if operation in ('integration_status', 'integration_catalog') and idempotency_key is not None:
            raise BrokerError('invalid_change', 400)
        return self.hosted.request(operation, organization_id, agent_id, profile_id=profile_id,
                                   actor_id=actor_id, idempotency_key=idempotency_key, **kwargs)

    def whatsapp_request(self, operation, organization_id, agent_id, profile_id=None, actor_id=None,
                         context=None, idempotency_key=None, **kwargs):
        validate_whatsapp_read(operation, context, idempotency_key, kwargs)
        canonical_uuid(actor_id)
        return self.hosted.request(operation, organization_id, agent_id, profile_id=profile_id,
                                   actor_id=actor_id, context=context, **kwargs)

    def close(self):
        self.hosted.close()
        if self.supabase_mcp:
            self.supabase_mcp.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binding', required=True)
    parser.add_argument('--data-directory', required=True)
    parser.add_argument('--socket', required=True)
    parser.add_argument('--peer-uid', type=int, default=999)
    parser.add_argument('--chief-owner-membership-file')
    parser.add_argument('--supabase-mcp-redirect-uri', default=os.environ.get('DOERS_SUPABASE_MCP_REDIRECT_URI'))
    parser.add_argument('--office-approval-database')
    parser.add_argument('--agent-bindings', default=os.environ.get('DOERS_AGENT_BINDINGS_FILE', ''))
    args = parser.parse_args()
    if args.peer_uid < 0:
        parser.error('--peer-uid must be nonnegative')
    os.umask(0o077)
    socket = private_path(args.socket)
    if socket.exists() and not socket.is_socket():
        raise ValueError('Guided integration socket path occupied')
    broker = GuidedIntegrationService(load_binding(args.binding), args.data_directory,
                                     api_key=os.environ.get('DOERS_COMPOSIO_API_KEY', ''),
                                     supabase_redirect_uri=args.supabase_mcp_redirect_uri,
                                     agent_bindings_file=args.agent_bindings,
                                     approval_database=args.office_approval_database)
    try:
        relay = relay_settings(os.environ, socket, args.peer_uid)
        membership = None
        if relay:
            if not args.chief_owner_membership_file:
                parser.error('Dedicated WhatsApp relay requires --chief-owner-membership-file')
            from backend.chief_owner_membership import ChiefOwnerMembership
            membership = ChiefOwnerMembership.from_file(private_path(args.chief_owner_membership_file))
        serve_guided(broker, socket, args.peer_uid, relay, membership)
    finally:
        broker.close()


if __name__ == '__main__':
    main()
