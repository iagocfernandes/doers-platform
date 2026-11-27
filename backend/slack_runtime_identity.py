"""Fail-closed proof that Composio and Hermes use one Slack principal.

The collaborators are deliberately injected.  This module neither reads tokens nor
opens a network connection; live adapters must call Slack ``auth.test`` and
``conversations.members`` with credentials owned by their respective services.
"""
import re
from uuid import UUID

from backend import integration_capabilities as access
from backend.operations import BrokerError, OperationClient


SLACK_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z')
PROFILE_ID = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}\Z')
MEMBERS_PAGE_SIZE = 200
MAX_MEMBER_PAGES = 10
SLACK_AUTH_TEST_ENDPOINT = 'https://slack.com/api/auth.test'


def _uuid(value):
    try:
        canonical = str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        return None
    return canonical if canonical == value else None


def _auth_identity(value):
    if not isinstance(value, dict) or value.get('ok') is not True:
        return None
    team_id, user_id = value.get('team_id'), value.get('user_id')
    if (not isinstance(team_id, str) or not SLACK_ID.fullmatch(team_id)
            or not isinstance(user_id, str)
            or not SLACK_ID.fullmatch(user_id)):
        return None
    return team_id, user_id


def _slack_identity(value, expected_team):
    """Normalize only the identity fields guaranteed by Slack ``auth.test``."""
    identity = _auth_identity(value)
    return identity if identity is not None and identity[0] == expected_team else None


def composio_slack_auth_test(proxy, account_id, user_id):
    """Call one fixed Slack method through one server-selected Composio account."""
    response = proxy('POST', '/tools/execute/proxy', {
        'connected_account_id': account_id, 'user_id': user_id,
        'endpoint': SLACK_AUTH_TEST_ENDPOINT, 'method': 'POST',
    })
    if not isinstance(response, dict) or type(response.get('status')) is not int:
        raise BrokerError('integration_response_invalid', 503)
    if response['status'] in (401, 403):
        raise BrokerError('integration_authorization_required', 409)
    data = response.get('data')
    if response['status'] != 200 or not isinstance(data, dict):
        raise BrokerError('integration_response_invalid', 503)
    if data.get('ok') is False:
        raise BrokerError('integration_authorization_required', 409)
    identity = _auth_identity(data)
    if identity is None:
        raise BrokerError('integration_response_invalid', 503)
    return {'ok': True, 'team_id': identity[0], 'user_id': identity[1]}


class ComposioSlackIdentityClient:
    """Private Unix-socket client for the scoped Composio ``auth.test`` proof."""

    def __init__(self, scope, socket_path=None, *, client=None):
        if (not isinstance(scope, (tuple, list)) or len(scope) != 3
                or _uuid(scope[0]) is None or _uuid(scope[1]) is None
                or not isinstance(scope[2], str) or not PROFILE_ID.fullmatch(scope[2])
                or (client is None) == (socket_path is None)
                or socket_path is not None and (not isinstance(socket_path, str)
                    or not socket_path.startswith('/') or len(socket_path) > 4096)):
            raise ValueError('Invalid Composio Slack identity client')
        self.scope = tuple(scope)
        self.client = client if client is not None else OperationClient(socket_path)
        if not callable(getattr(self.client, 'request', None)):
            raise ValueError('Invalid Composio Slack identity client')

    def auth_test(self, **identity):
        if set(identity) != {'organization_id', 'agent_id', 'actor_id',
                            'profile_id', 'account_ref'}:
            raise BrokerError('invalid_change', 400)
        if ((identity['organization_id'], identity['agent_id'], identity['profile_id'])
                != self.scope or _uuid(identity['actor_id']) is None
                or not isinstance(identity['account_ref'], str)
                or not access.ACCOUNT_REF.fullmatch(identity['account_ref'])):
            raise BrokerError('not_found', 404)
        return self.client.request(
            access.SLACK_AUTH_TEST_OPERATION, *self.scope[:2],
            profile_id=self.scope[2], actor_id=identity['actor_id'],
            account_ref=identity['account_ref'])


class SlackRuntimeIdentityVerifier:
    """Authorize an event only from current, independently verified identities.

    ``composio`` implements ``auth_test`` for the effective connected account.
    ``native`` implements ``auth_test`` and ``conversations_members`` for the
    Hermes Slack credential. ``actors`` implements ``current_actor`` against the
    current Doers membership and explicit Slack OIDC binding. The human Slack
    subject is independent from the executor returned by ``auth.test``.

    The two ``auth.test`` results must identify the exact same Slack ``team_id``
    and ``user_id``. Workspace equality alone is intentionally insufficient.
    """

    def __init__(self, composio, native, actors, *, max_member_pages=MAX_MEMBER_PAGES):
        methods = ((composio, 'auth_test'), (native, 'auth_test'),
                   (native, 'conversations_members'), (actors, 'current_actor'))
        if (any(not callable(getattr(target, method, None)) for target, method in methods)
                or type(max_member_pages) is not int
                or not 1 <= max_member_pages <= MAX_MEMBER_PAGES):
            raise ValueError('Invalid Slack runtime identity verifier')
        self.composio = composio
        self.native = native
        self.actors = actors
        self.max_member_pages = max_member_pages

    @staticmethod
    def _valid_scope(identity):
        return (_uuid(identity.get('organization_id')) is not None
                and _uuid(identity.get('agent_id')) is not None
                and _uuid(identity.get('actor_id')) is not None
                and isinstance(identity.get('profile_id'), str)
                and PROFILE_ID.fullmatch(identity['profile_id']) is not None
                and isinstance(identity.get('team_id'), str)
                and SLACK_ID.fullmatch(identity['team_id']) is not None
                and isinstance(identity.get('channel_id'), str)
                and SLACK_ID.fullmatch(identity['channel_id']) is not None
                and isinstance(identity.get('slack_user_id'), str)
                and SLACK_ID.fullmatch(identity['slack_user_id']) is not None
                and isinstance(identity.get('account_ref'), str)
                and access.ACCOUNT_REF.fullmatch(identity['account_ref']) is not None)

    @staticmethod
    def _actor_is_current(proof, identity):
        expected = {
            'organization_id': identity['organization_id'],
            'agent_id': identity['agent_id'],
            'actor_id': identity['actor_id'],
            'profile_id': identity['profile_id'],
            'team_id': identity['team_id'],
            'slack_user_id': identity['slack_user_id'],
            'active': True,
        }
        return isinstance(proof, dict) and proof == expected

    def _channel_members_include(self, identity, required):
        cursor = ''
        seen_cursors = set()
        found = set()
        for _ in range(self.max_member_pages):
            page = self.native.conversations_members(
                organization_id=identity['organization_id'],
                agent_id=identity['agent_id'], profile_id=identity['profile_id'],
                team_id=identity['team_id'], channel_id=identity['channel_id'],
                cursor=cursor, limit=MEMBERS_PAGE_SIZE)
            if not isinstance(page, dict) or page.get('ok') is not True:
                return False
            members = page.get('members')
            metadata = page.get('response_metadata', {})
            if (not isinstance(members, list) or len(members) > MEMBERS_PAGE_SIZE
                    or not isinstance(metadata, dict)):
                return False
            for member in members:
                if not isinstance(member, str) or not SLACK_ID.fullmatch(member):
                    return False
                if member in required:
                    found.add(member)
            if found == required:
                return True
            next_cursor = metadata.get('next_cursor', '')
            if not isinstance(next_cursor, str) or len(next_cursor) > 512:
                return False
            if not next_cursor:
                return False
            if next_cursor == cursor or next_cursor in seen_cursors:
                return False
            seen_cursors.add(next_cursor)
            cursor = next_cursor
        return False

    def __call__(self, **identity):
        if set(identity) != {
                'organization_id', 'agent_id', 'actor_id', 'profile_id',
                'team_id', 'channel_id', 'slack_user_id', 'account_ref'}:
            return False
        if not self._valid_scope(identity):
            return False
        try:
            actor = self.actors.current_actor(
                organization_id=identity['organization_id'],
                agent_id=identity['agent_id'], actor_id=identity['actor_id'],
                profile_id=identity['profile_id'],
                team_id=identity['team_id'],
                slack_user_id=identity['slack_user_id'])
            if not self._actor_is_current(actor, identity):
                return False
            composio = _slack_identity(self.composio.auth_test(
                organization_id=identity['organization_id'],
                agent_id=identity['agent_id'], actor_id=identity['actor_id'],
                profile_id=identity['profile_id'],
                account_ref=identity['account_ref']), identity['team_id'])
            native = _slack_identity(self.native.auth_test(
                organization_id=identity['organization_id'],
                agent_id=identity['agent_id'], profile_id=identity['profile_id']),
                identity['team_id'])
            if composio is None or native is None or composio != native:
                return False
            return self._channel_members_include(
                identity, {native[1], identity['slack_user_id']})
        except Exception:
            return False
