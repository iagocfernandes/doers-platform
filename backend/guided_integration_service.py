"""Single-binding hosted account consent, without a native agent home or executor."""
import argparse
import json
import os
import stat

from backend.integration_configuration_service import (
    DisabledBridge, private_database, private_directory, private_path,
)
from backend.operations import BrokerError
from backend.supabase_mcp_contract import (
    OPERATIONS as SUPABASE_MCP_OPERATIONS, SCOPE_KEYS, project_catalog, unavailable, validate_parameters,
)
from backend.tenant_integration_broker import IntegrationBroker, canonical_uuid
from backend.tenant_integrations import ComposioConnectStore
from backend import whatsapp_connected_reads as connected_reads

from backend.whatsapp_integration_ingress import (
    TOOLS, WHATSAPP_PRIVATE, relay_settings, serve_guided, validate_whatsapp_read,
)

MAX_BINDING_BYTES = 16384
GUIDED_OPERATIONS = frozenset(('integration_status', 'integration_catalog',
                               'composio_connect', 'composio_disconnect'))
GMAIL_SEARCH = 'gmail_search_messages'


def checked_binding(value):
    if (not isinstance(value, dict) or
            not {'organization_id', 'agent_id', 'profile_id'} <= set(value) or
            set(value) - {'organization_id', 'agent_id', 'profile_id', 'composio', 'supabase_projects'} or
            value['profile_id'] != 'default'):
        raise ValueError('Invalid guided integration binding')
    try:
        canonical_uuid(value['organization_id'])
        canonical_uuid(value['agent_id'])
    except BrokerError:
        raise ValueError('Invalid guided integration identity') from None
    config = value.get('composio', {})
    if not isinstance(config, dict) or set(config) - {'auth_configs', 'callback_url'}:
        raise ValueError('Invalid guided integration configuration')
    if 'supabase_projects' in value:
        project_catalog(value['supabase_projects'])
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
    def __init__(self, binding, data_directory, *, api_key='', transport=None, supabase_redirect_uri=None, _profile='default'):
        binding = checked_binding(binding)
        if not isinstance(api_key, str) or len(api_key) > 4096 or any(c.isspace() for c in api_key):
            raise ValueError('Invalid guided integration service credential')
        directory = private_directory(data_directory)
        self.children = {}
        self.child_args = (binding, directory, api_key, transport)
        config = binding.get('composio', {})
        self.composio = ComposioConnectStore(private_database(directory / 'composio.sqlite'),
            (binding['organization_id'], binding['agent_id'], _profile),
            api_key=api_key, auth_configs=config.get('auth_configs'),
            callback_url=config.get('callback_url'), transport=transport)
        self.supabase_mcp = None
        self.supabase_projects = binding.get('supabase_projects')
        try:
            if supabase_redirect_uri:
                from backend.supabase_mcp import SupabaseMCP
                projects = {row['project_ref']: row['name'] for row in self.supabase_projects or ()}
                self.supabase_mcp = SupabaseMCP(directory / 'supabase-mcp', self.composio.scope,
                                               supabase_redirect_uri, projects=projects or None)
            self.broker = IntegrationBroker(dict(binding, profile_id=_profile), private_database(directory / 'commands.sqlite'),
                                            DisabledBridge(), composio=self.composio)
        except Exception:
            if self.supabase_mcp:
                self.supabase_mcp.close()
            self.composio.close()
            raise

    def request(self, operation, organization_id, agent_id, profile_id=None, actor_id=None,
                idempotency_key=None, **kwargs):
        if kwargs.get('context') == WHATSAPP_PRIVATE:
            raise BrokerError('integration_access_denied', 403)
        # Check identity before even reporting which operations this service supports.
        if self.composio.scope == (organization_id, agent_id, 'default') and profile_id != 'default':
            from backend.named_profile_integrations import require_profile, READS, HOSTED
            if not os.environ.get('DOERS_INTEGRATION_REGISTRY_SOCKET'):
                raise BrokerError('not_found', 404)
            canonical_uuid(actor_id)
            require_profile((organization_id, agent_id, profile_id))
            if operation not in HOSTED | READS:
                raise BrokerError('profile_unsupported', 409)
            if profile_id not in self.children:
                binding, directory, key, transport = self.child_args
                self.children[profile_id] = GuidedIntegrationService(binding, directory, api_key=key,
                    transport=transport, _profile=profile_id)
            result = self.children[profile_id].request(operation, organization_id, agent_id, profile_id,
                                                      actor_id, idempotency_key, **kwargs)
            if operation in READS:
                return dict(organization_id=organization_id, agent_id=agent_id, profile_id=profile_id, result=result)
            return result
        if (organization_id, agent_id, profile_id) != self.composio.scope:
            raise BrokerError('not_found', 404)
        canonical_uuid(actor_id)
        if isinstance(operation, str) and operation in SUPABASE_MCP_OPERATIONS:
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
        if operation == 'integration_read_tools':
            if idempotency_key is not None or kwargs:
                raise BrokerError('invalid_change', 400)
            return {'tools': self._office_gmail_tools(actor_id)}
        if operation == 'integration_read_execute':
            if (idempotency_key is not None or set(kwargs) != {'tool_name', 'arguments'}
                    or not isinstance(kwargs['tool_name'], str) or not isinstance(kwargs['arguments'], dict)):
                raise BrokerError('invalid_change', 400)
            if kwargs['tool_name'] != GMAIL_SEARCH:
                raise BrokerError('integration_context_unsupported', 403)
            return connected_reads.read(self.composio, actor_id, GMAIL_SEARCH, kwargs['arguments'])
        if operation not in GUIDED_OPERATIONS:
            if operation in ('whatsapp_connect', 'whatsapp_disconnect'):
                raise BrokerError('integration_not_configured', 503)
            raise BrokerError('invalid_change', 400)
        if operation in ('integration_status', 'integration_catalog') and idempotency_key is not None:
            raise BrokerError('invalid_change', 400)
        result = self.broker.request(operation, organization_id, agent_id, profile_id, actor_id,
                                     idempotency_key, **kwargs)
        for row in result.get('integrations', ()):
            if row.get('id') == 'gmail' and row.get('state') == 'connected':
                row['agent_read_actions'] = self._office_gmail_tools(actor_id)
        return result

    def _office_gmail_tools(self, actor_id):
        try:
            with self.composio.budget(2), self.composio._locked():
                connected_reads._authorized_account(self.composio, actor_id, 'gmail')
        except BrokerError:
            # Listing may omit unverified tools. Execution rechecks and reports the cause.
            return []
        return [GMAIL_SEARCH]

    def whatsapp_request(self, operation, organization_id, agent_id, profile_id=None, actor_id=None,
                         context=None, idempotency_key=None, **kwargs):
        from backend.whatsapp_connected_reads import read, tools

        validate_whatsapp_read(operation, context, idempotency_key, kwargs)
        if (organization_id, agent_id, profile_id) != self.composio.scope:
            raise BrokerError('not_found', 404)
        canonical_uuid(actor_id)
        return (tools(self.composio, actor_id) if operation == TOOLS else
                read(self.composio, actor_id, kwargs['tool_name'], kwargs['arguments']))

    def close(self):
        for child in self.children.values():
            child.close()
        self.broker.db.close()
        self.composio.close()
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
    args = parser.parse_args()
    if args.peer_uid < 0:
        parser.error('--peer-uid must be nonnegative')
    os.umask(0o077)
    socket = private_path(args.socket)
    if socket.exists() and not socket.is_socket():
        raise ValueError('Guided integration socket path occupied')
    broker = GuidedIntegrationService(load_binding(args.binding), args.data_directory,
                                     api_key=os.environ.get('DOERS_COMPOSIO_API_KEY', ''),
                                     supabase_redirect_uri=args.supabase_mcp_redirect_uri)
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
