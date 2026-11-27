"""Bounded client for the read-only Slack identity bridge in the Hermes gateway."""
import json
import re
import socket
from uuid import UUID


MAX_WIRE_BYTES = 4096
SLACK_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z')
BINDING_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z')


def _uuid(value):
    canonical = str(UUID(value))
    if canonical != value:
        raise ValueError()
    return canonical


class SlackRuntimeIdentityClient:
    """Expose only ``auth_test`` and ``conversations_members`` for fixed bindings."""

    def __init__(self, socket_path, bindings, timeout=5):
        if (not isinstance(socket_path, str) or not socket_path.startswith('/')
                or len(socket_path) > 4096 or not isinstance(bindings, list)
                or not 1 <= len(bindings) <= 64 or type(timeout) not in (int, float)
                or not 0 < timeout <= 10):
            raise ValueError('Invalid Slack runtime identity client')
        self.socket_path, self.timeout, self.bindings = socket_path, timeout, {}
        for item in bindings:
            if not isinstance(item, dict) or set(item) != {
                    'organization_id', 'agent_id', 'profile_id', 'team_id',
                    'channel_id', 'binding_id'}:
                raise ValueError('Invalid Slack runtime identity binding')
            try:
                key = (_uuid(item['organization_id']), _uuid(item['agent_id']), item['profile_id'])
            except (ValueError, TypeError, AttributeError):
                raise ValueError('Invalid Slack runtime identity binding') from None
            if (not isinstance(key[2], str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', key[2])
                    or not all(isinstance(item[name], str) and SLACK_ID.fullmatch(item[name])
                               for name in ('team_id', 'channel_id'))
                    or not isinstance(item['binding_id'], str)
                    or not BINDING_ID.fullmatch(item['binding_id']) or key in self.bindings):
                raise ValueError('Invalid Slack runtime identity binding')
            self.bindings[key] = dict(item)

    def _binding(self, organization_id, agent_id, profile_id):
        value = self.bindings.get((organization_id, agent_id, profile_id))
        if value is None:
            raise RuntimeError('slack_runtime_identity_unavailable')
        return value

    def _request(self, body):
        encoded = json.dumps(body, separators=(',', ':')).encode() + b'\n'
        if len(encoded) > MAX_WIRE_BYTES:
            raise RuntimeError('slack_runtime_identity_invalid_request')
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
            stream.settimeout(self.timeout)
            stream.connect(self.socket_path)
            stream.sendall(encoded)
            response = bytearray()
            while b'\n' not in response and len(response) <= MAX_WIRE_BYTES:
                chunk = stream.recv(MAX_WIRE_BYTES + 1 - len(response))
                if not chunk:
                    break
                response.extend(chunk)
        if len(response) > MAX_WIRE_BYTES or not response.endswith(b'\n'):
            raise RuntimeError('slack_runtime_identity_invalid_response')
        value = json.loads(response)
        if not isinstance(value, dict) or set(value) != {'ok', 'data'} or value['ok'] is not True:
            raise RuntimeError('slack_runtime_identity_unavailable')
        return value['data']

    def auth_test(self, *, organization_id, agent_id, profile_id):
        binding = self._binding(organization_id, agent_id, profile_id)
        return self._request({'v': 1, 'operation': 'auth_test',
                              'binding_id': binding['binding_id']})

    def conversations_members(self, *, organization_id, agent_id, profile_id,
                              team_id, channel_id, cursor, limit):
        binding = self._binding(organization_id, agent_id, profile_id)
        if team_id != binding['team_id'] or channel_id != binding['channel_id']:
            raise RuntimeError('slack_runtime_identity_scope_mismatch')
        return self._request({'v': 1, 'operation': 'conversations_members',
                              'binding_id': binding['binding_id'], 'cursor': cursor,
                              'limit': limit})
