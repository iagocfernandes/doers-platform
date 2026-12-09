"""Workspace tools restricted to an authenticated, active Office chat turn."""
import hashlib
import re

from fastapi import HTTPException

from backend.office_view import PROFILE_ID
from backend.office_workspace_pages import workspace_page_url
from backend.operations import BrokerError, REQUESTER_TOKEN
from backend.platform import Settings, SupabaseGateway


WORKSPACE_TOOLS = {
    'doers_workspace_list_pages': ('Liste as páginas autorizadas e suas revisões de coleção.', {}),
    'doers_workspace_get_page': ('Leia a página autorizada, seu documento, revisão e link no perfil atual.',
                                 {'target': {'type': 'string'}}),
    'doers_workspace_create_page': ('Crie uma página. Use a revisão da coleção de filhas do pai ou da raiz.',
                                    {'target': {'type': ['string', 'null']}, 'args': {'type': 'object'}}),
    'doers_workspace_patch_page': ('Edite o título ou corpo de uma página. Use a revisão lida da página.',
                                   {'target': {'type': 'string'}, 'args': {'type': 'object'}}),
    'doers_workspace_patch_blocks': ('Aplique operações de bloco em lote usando a revisão lida da página.',
                                     {'target': {'type': 'string'}, 'args': {'type': 'object'}}),
}
MUTATIONS = {
    'doers_workspace_create_page': frozenset(('title', 'document')),
    'doers_workspace_patch_page': frozenset(('title', 'document')),
    'doers_workspace_patch_blocks': frozenset(('operations',)),
}
OFFICE_SESSION = re.compile(r'office_[0-9a-f]{64}')
WORKSPACE_FIELDS = {'target', 'args', 'expected_revision', 'idempotency_key'}
IDENTIFICATION = {
    'expected_revision': {'type': 'integer', 'minimum': 1},
    'idempotency_key': {'type': 'string', 'format': 'uuid'},
}


def parameters(name):
    _, fields = WORKSPACE_TOOLS[name]
    properties = dict(fields)
    if name in MUTATIONS:
        properties.update(IDENTIFICATION)
        if name.endswith('patch_blocks'):
            args = {'operations': {'type': 'array', 'minItems': 1, 'maxItems': 20,
                'description': 'insert usa parent_id, after_id, block. replace usa block_id, block. '
                'remove usa block_id. move usa block_id, parent_id, after_id. Cada objeto inclui op.'}}
            required = ['operations']
        else:
            args = {'title': {'type': 'string'}, 'document': {'type': 'object', 'description': 'Documento Tiptap JSON.'}}
            required = ['title'] if name.endswith('create_page') else []
        properties['args'] = {'type': 'object', 'properties': args, 'required': required, 'additionalProperties': False}
    return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}


class OfficeWorkspaceTools:
    def __init__(self, office, config, gateway=None):
        self.office, self.db = office, office.db
        self.tokens = {}
        self.enabled_profiles = {}
        for entry in config.get('bindings', []):
            profiles = entry.get('workspace_tool_profiles', [])
            if (not isinstance(profiles, list) or any(not isinstance(p, str) or p not in entry['profiles'] for p in profiles) or
                    len(profiles) != len(set(profiles))):
                raise ValueError('Invalid workspace tool profiles')
            self.enabled_profiles[(entry['organization_id'], entry['agent_id'])] = frozenset(profiles)
        if gateway is None and 'workspace_auth' in config:
            auth = config['workspace_auth']
            settings = Settings(mode='supabase', supabase_url=auth['url'], supabase_key=auth['publishable_key'])
            if not settings.configured:
                raise ValueError('Invalid workspace authorization settings')
            gateway = SupabaseGateway(settings)
        self.gateway = gateway

    def enabled(self, context, profile):
        scope = context[:2]
        return (self.gateway is not None and profile in self.enabled_profiles.get(scope, ()) and
                profile in self.office.bindings.get(scope, ()))

    def remember(self, context, conversation, round_id, authority, token):
        if (self.gateway is None or not authority or authority['role'] not in ('owner', 'operator') or
                not isinstance(token, str) or not REQUESTER_TOKEN.fullmatch(token)):
            return
        rows = self.db.execute('''SELECT r.id,r.profile FROM office_runs AS r
            JOIN office_conversations AS c ON c.id=r.conversation
            WHERE c.id=? AND r.round=? AND c.kind='chat' AND c.purpose IS NULL AND r.phase='participant' ''',
            (conversation, round_id)).fetchall()
        for row in rows:
            if self.enabled(context, row['profile']):
                self.tokens[row['id']] = token

    def forget(self, run_id):
        self.tokens.pop(run_id, None)

    def _active(self, session, profile=None):
        if not isinstance(session, str) or not OFFICE_SESSION.fullmatch(session):
            raise BrokerError('not_found', 404)
        rows = self.db.execute('''SELECT r.id,r.profile,c.id AS conversation,c.organization,c.agent,c.actor
            FROM office_runs AS r JOIN office_conversations AS c ON c.id=r.conversation
            WHERE r.native_session=? AND r.attempts>0 AND r.status IN ('queued','running')
                AND r.phase='participant' AND c.kind='chat' AND c.purpose IS NULL LIMIT 2''', (session,)).fetchall()
        if len(rows) != 1 or profile is not None and rows[0]['profile'] != profile:
            raise BrokerError('not_found', 404)
        row = rows[0]
        context = (row['organization'], row['agent'], row['actor'])
        # Older conversation identifiers were derived from public fields. Their
        # native history stays readable, but cannot attest a workspace tool caller.
        legacy_session = 'office_' + hashlib.sha256(':'.join((*context, row['conversation'], row['profile'])).encode()).hexdigest()
        token = self.tokens.get(row['id'])
        if session == legacy_session or not token or not self.enabled(context, row['profile']):
            raise BrokerError('not_found', 404)
        return row['id'], context, token

    def available(self, session):
        if self.gateway is None:
            return []
        with self.office.lock:
            try:
                self._active(session)
            except BrokerError:
                return []
            return list(WORKSPACE_TOOLS)

    def _authorize(self, context, token, *, mutate):
        org, agent, actor = context
        try:
            user, verified = self.gateway.verify('Bearer ' + token)
            if user['id'] != actor:
                raise BrokerError('not_found', 404)
            rows = self.gateway.agents(user, verified, org, agent)
            if len(rows) != 1 or rows[0].get('status') != 'active':
                raise BrokerError('not_found', 404)
            roles = {m.get('role') for m in self.gateway.memberships(user, verified, org) if m.get('organization_id') == org}
        except HTTPException as error:
            raise (BrokerError('broker_unavailable', 503) if error.status_code >= 500 else
                   BrokerError('not_found', 404)) from None
        if not roles:
            raise BrokerError('not_found', 404)
        if mutate and not roles.intersection(('owner', 'operator')):
            raise BrokerError('operator_required', 403)

    def execute(self, session, profile, name, arguments):
        if not isinstance(profile, str) or not PROFILE_ID.fullmatch(profile):
            raise BrokerError('not_found', 404)
        if not isinstance(name, str) or name not in WORKSPACE_TOOLS or not isinstance(arguments, dict):
            raise BrokerError('invalid_change', 400)
        with self.office.lock:
            attestation = self._active(session, profile)
        _, context, token = attestation
        self._authorize(context, token, mutate=name in MUTATIONS)
        self.office._refresh_profiles(context[:2], required=True)
        with self.office.lock:
            if self._active(session, profile) != attestation:
                raise BrokerError('not_found', 404)
            return self._execute(context, profile, name, arguments)

    def _execute(self, context, profile, name, values):
        service = self.office.workspace_pages
        if name == 'doers_workspace_list_pages' and not values:
            return service.list(context)
        if name == 'doers_workspace_get_page' and set(values) == {'target'}:
            response = service.get(context, values['target'])
            return response | {'url': workspace_page_url(*context[:2], profile, response['item']['id'])}
        if name not in MUTATIONS or set(values) != WORKSPACE_FIELDS:
            raise BrokerError('invalid_change', 400)
        args = values['args']
        if not isinstance(args, dict) or not args or set(args) - MUTATIONS[name]:
            raise BrokerError('invalid_change', 400)
        target = values['target']
        body = {key: values[key] for key in IDENTIFICATION} | args
        if name == 'doers_workspace_create_page':
            body['parent_id'] = target
            target = None
        elif target is None:
            raise BrokerError('invalid_change', 400)
        response = service.mutate(context, body, page_id=target, profile=profile,
                                  patch_blocks=name == 'doers_workspace_patch_blocks')
        item, command = response['item'], response['command']
        scope = {'organization_id': context[0], 'agent_id': context[1], 'profile_id': profile}
        result = {'reference': item['id'], **scope, 'url': workspace_page_url(**scope, page_id=item['id'])}
        if 'collection_revision' in response:
            result['collection_revision'] = response['collection_revision']
        return {'command_id': command['id'], 'result': result, 'revision': command['revision'],
                'actor': command['actor'], 'replayed': command['replayed']}
