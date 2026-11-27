"""Private construction boundary for personal Doers to Slack actor bindings."""
from dataclasses import dataclass
import json
from pathlib import Path
import stat
from urllib.parse import urlsplit
from uuid import UUID

from backend.operations import BrokerError
from backend.slack_actor_binding import PROFILE_ID, SLACK_ID, SlackActorBindingStore


MAX_CONFIG_BYTES = 64 * 1024
MAX_SCOPES = 64


def _canonical_uuid(value):
    try:
        canonical = str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise ValueError('Invalid Slack OIDC scope') from None
    if value != canonical:
        raise ValueError('Invalid Slack OIDC scope')
    return canonical


def _private_path(value):
    if not isinstance(value, str):
        raise ValueError('Invalid private path')
    path = Path(value)
    source_root = Path(__file__).resolve().parents[1]
    if (not path.is_absolute() or '..' in path.parts
            or path.resolve().is_relative_to(source_root)):
        raise ValueError('Invalid private path')
    return path.resolve()


def _private_file(value, *, maximum):
    path = Path(value) if isinstance(value, str) else None
    if path is None or path.is_symlink():
        raise ValueError('Invalid private file')
    resolved = _private_path(value)
    try:
        metadata = path.stat(follow_symlinks=False)
    except OSError:
        raise ValueError('Invalid private file') from None
    if (not stat.S_ISREG(metadata.st_mode) or metadata.st_size > maximum
            or metadata.st_mode & 0o077):
        raise ValueError('Invalid private file')
    return resolved


class _RequestMembership:
    """Rechecks the exact request JWT without sharing it with another request."""

    def __init__(self, gateway, profiles, user, token):
        self.gateway = gateway
        self.profiles = profiles
        self.user = dict(user)
        self.token = token

    def current_actor(self, **scope):
        active = False
        try:
            if scope['actor_id'] != self.user['id']:
                raise ValueError('Actor changed')
            rows = self.gateway.agents(
                self.user, self.token, scope['organization_id'], scope['agent_id'])
            catalog = self.profiles(scope['organization_id'], scope['agent_id'])
            profiles = catalog.get('profiles') if isinstance(catalog, dict) else None
            active = (len(rows) == 1 and rows[0].get('status') == 'active'
                      and isinstance(profiles, list) and len(profiles) <= 32
                      and any(isinstance(item, dict)
                              and item.get('id') == scope['profile_id']
                              and item.get('available') is True for item in profiles))
        except Exception:
            active = False
        return {
            'organization_id': scope['organization_id'],
            'agent_id': scope['agent_id'],
            'actor_id': scope['actor_id'],
            'profile_id': scope['profile_id'],
            'active': active,
        }


class _ConfiguredTeams:
    def __init__(self, scopes):
        self.scopes = scopes

    def current_team(self, **scope):
        key = (scope['organization_id'], scope['agent_id'], scope['profile_id'])
        configured = self.scopes.get(key)
        return {
            'organization_id': scope['organization_id'],
            'agent_id': scope['agent_id'],
            'profile_id': scope['profile_id'],
            'team_id': scope['team_id'],
            'active': configured == scope['team_id'],
        }


@dataclass
class SlackActorBindingRequestContext:
    store: SlackActorBindingStore
    verifier: object
    organization_id: str
    agent_id: str
    profile_id: str
    team_id: str

    def __enter__(self):
        return self

    def __exit__(self, _kind, _value, _traceback):
        self.store.close()

    def authorization_url(self, *, state, nonce):
        return self.verifier.authorization_url(state=state, nonce=nonce)


class SlackActorBindingFactory:
    """Owns immutable private configuration and opens a JWT-pinned store per request."""

    def __init__(self, database, scopes, verifier, audience, gateway, profiles):
        if (not isinstance(scopes, dict) or not scopes
                or not callable(getattr(verifier, 'authorization_url', None))
                or not callable(getattr(verifier, 'verify', None))
                or not callable(profiles)):
            raise ValueError('Invalid Slack actor binding factory')
        self.database = Path(database)
        self.scopes = dict(scopes)
        self.verifier = verifier
        self.audience = audience
        self.gateway = gateway
        self.profiles = profiles
        self.teams = _ConfiguredTeams(self.scopes)

    @classmethod
    def from_file(cls, filename, *, gateway, profiles):
        path = _private_file(filename, maximum=MAX_CONFIG_BYTES)
        try:
            config = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, UnicodeError, json.JSONDecodeError):
            raise ValueError('Invalid Slack OIDC configuration') from None
        expected = {'database', 'client_id', 'client_secret_file', 'panel_origin',
                    'redirect_uri', 'scopes'}
        if not isinstance(config, dict) or set(config) != expected:
            raise ValueError('Invalid Slack OIDC configuration')
        database = _private_path(config['database'])
        if Path(config['database']).is_symlink():
            raise ValueError('Invalid Slack OIDC database')
        secret_file = _private_file(config['client_secret_file'], maximum=4096)
        try:
            secret = secret_file.read_text(encoding='utf-8').strip()
        except (OSError, UnicodeError):
            raise ValueError('Invalid Slack OIDC secret') from None
        client_id, redirect_uri, panel_origin = (
            config['client_id'], config['redirect_uri'], config['panel_origin'])
        try:
            redirect = urlsplit(redirect_uri)
            origin = urlsplit(panel_origin)
            port = redirect.port
            origin_port = origin.port
        except (TypeError, ValueError):
            raise ValueError('Invalid Slack OIDC redirect') from None
        expected_redirect = panel_origin.rstrip('/') + '/integrations/oauth/callback'
        if (not isinstance(secret, str) or not 16 <= len(secret) <= 4096
                or any(char.isspace() for char in secret)
                or not isinstance(client_id, str) or SLACK_ID.fullmatch(client_id) is None
                or len(client_id) > 256 or redirect.scheme != 'https' or not redirect.hostname
                or redirect.username or redirect.password or redirect.fragment or redirect.query
                or port is not None and not 1 <= port <= 65535
                or origin.scheme != 'https' or not origin.hostname or origin.path not in ('', '/')
                or origin.username or origin.password or origin.query or origin.fragment
                or origin_port is not None and not 1 <= origin_port <= 65535
                or redirect_uri != expected_redirect or len(redirect_uri) > 2048):
            raise ValueError('Invalid Slack OIDC configuration')
        rows = config['scopes']
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_SCOPES:
            raise ValueError('Invalid Slack OIDC scopes')
        scopes = {}
        for row in rows:
            if (not isinstance(row, dict)
                    or set(row) != {'organization_id', 'agent_id', 'profile_id', 'team_id'}):
                raise ValueError('Invalid Slack OIDC scope')
            organization_id = _canonical_uuid(row['organization_id'])
            agent_id = _canonical_uuid(row['agent_id'])
            profile_id, team_id = row['profile_id'], row['team_id']
            if (not isinstance(profile_id, str) or PROFILE_ID.fullmatch(profile_id) is None
                    or not isinstance(team_id, str) or SLACK_ID.fullmatch(team_id) is None):
                raise ValueError('Invalid Slack OIDC scope')
            key = (organization_id, agent_id, profile_id)
            if key in scopes:
                raise ValueError('Duplicate Slack OIDC scope')
            scopes[key] = team_id
        from backend.slack_oidc import SlackOidcVerifier
        verifier = SlackOidcVerifier(client_id, secret, redirect_uri)
        return cls(database, scopes, verifier, client_id, gateway, profiles)

    def close(self):
        close = getattr(self.verifier, 'close', None)
        if callable(close):
            close()

    def request_context(self, *, user, token, organization_id, agent_id, profile_id):
        key = (organization_id, agent_id, profile_id)
        team_id = self.scopes.get(key)
        if (team_id is None or not isinstance(user, dict)
                or not isinstance(user.get('id'), str) or not isinstance(token, str)):
            raise BrokerError('not_found', 404)
        membership = _RequestMembership(
            self.gateway, self.profiles, user, token)
        store = SlackActorBindingStore(
            self.database, membership, self.teams, self.verifier, self.audience)
        return SlackActorBindingRequestContext(
            store, self.verifier, organization_id, agent_id, profile_id, team_id)
