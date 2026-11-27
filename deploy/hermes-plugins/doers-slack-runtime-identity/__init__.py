"""Read-only Slack runtime identity bridge; no message-send surface exists."""
import asyncio
import json
import os
from pathlib import Path
import re
import socket
import stat
import struct


MAX_WIRE_BYTES = 4096
SLACK_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z')
BINDING_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z')
_bridge = None


def _config(adapter):
    extra = getattr(getattr(adapter, 'config', None), 'extra', None)
    value = extra.get('doers_identity_bridge') if isinstance(extra, dict) else None
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {
            'enabled', 'socket_path', 'peer_uid', 'socket_mode', 'socket_gid', 'bindings'}:
        raise ValueError('invalid Doers Slack identity bridge configuration')
    if value['enabled'] is not True:
        return None
    path = value['socket_path']
    if (not isinstance(path, str) or not path.startswith('/') or len(path) > 4096
            or type(value['peer_uid']) is not int or value['peer_uid'] < 0
            or value['socket_mode'] not in (0o600, 0o660)
            or type(value['socket_gid']) is not int or value['socket_gid'] < -1
            or not isinstance(value['bindings'], list) or not 1 <= len(value['bindings']) <= 64):
        raise ValueError('invalid Doers Slack identity bridge configuration')
    bindings = {}
    for item in value['bindings']:
        if not isinstance(item, dict) or set(item) != {
                'binding_id', 'team_id', 'channel_id', 'allowed_user_ids'}:
            raise ValueError('invalid Doers Slack identity binding')
        allowed = item['allowed_user_ids']
        if (not isinstance(item['binding_id'], str) or not BINDING_ID.fullmatch(item['binding_id'])
                or item['binding_id'] in bindings
                or not all(isinstance(item[name], str) and SLACK_ID.fullmatch(item[name])
                           for name in ('team_id', 'channel_id'))
                or not isinstance(allowed, list) or not 1 <= len(allowed) <= 256
                or len(allowed) != len(set(allowed))
                or not all(isinstance(user, str) and SLACK_ID.fullmatch(user) for user in allowed)):
            raise ValueError('invalid Doers Slack identity binding')
        bindings[item['binding_id']] = dict(item, allowed_user_ids=frozenset(allowed))
    return dict(value, bindings=bindings)


class _Bridge:
    def __init__(self, adapter, config):
        self.adapter, self.config, self.server = adapter, config, None

    def update_adapter(self, adapter, config):
        if config != self.config:
            raise ValueError('Doers Slack identity bridge configuration changed during runtime')
        self.adapter = adapter

    async def start(self):
        path = Path(self.config['socket_path'])
        parent = path.parent
        metadata = parent.lstat()
        if not stat.S_ISDIR(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode):
            raise ValueError('invalid Doers Slack identity socket directory')
        if path.exists() or path.is_symlink():
            existing = path.lstat()
            if not stat.S_ISSOCK(existing.st_mode) or existing.st_uid != os.getuid():
                raise ValueError('Doers Slack identity socket path occupied')
            path.unlink()
        self.server = await asyncio.start_unix_server(self._handle, path=str(path), limit=MAX_WIRE_BYTES + 1)
        os.chmod(path, self.config['socket_mode'])
        if self.config['socket_gid'] >= 0:
            os.chown(path, -1, self.config['socket_gid'])

    def _client_allowed(self, writer):
        peer = writer.get_extra_info('socket')
        if peer is None or not hasattr(socket, 'SO_PEERCRED'):
            return False
        _pid, uid, _gid = struct.unpack('3i', peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        return uid == self.config['peer_uid']

    async def _auth(self, binding):
        client = self.adapter._get_client(binding['channel_id'], team_id=binding['team_id'])
        value = await client.auth_test()
        team_id, user_id = value.get('team_id'), value.get('user_id')
        if (value.get('ok') is not True or team_id != binding['team_id']
                or not isinstance(user_id, str) or not SLACK_ID.fullmatch(user_id)):
            raise ValueError()
        return {'ok': True, 'team_id': team_id, 'user_id': user_id}

    async def _members(self, binding, cursor, limit):
        if (not isinstance(cursor, str) or len(cursor) > 512 or type(limit) is not int
                or not 1 <= limit <= 200):
            raise ValueError()
        identity = await self._auth(binding)
        client = self.adapter._get_client(binding['channel_id'], team_id=binding['team_id'])
        value = await client.conversations_members(
            channel=binding['channel_id'], cursor=cursor or None, limit=limit)
        members = value.get('members')
        metadata = value.get('response_metadata', {})
        if (value.get('ok') is not True or not isinstance(members, list)
                or len(members) > limit or not isinstance(metadata, dict)
                or not isinstance(metadata.get('next_cursor', ''), str)):
            raise ValueError()
        visible = binding['allowed_user_ids'] | {identity['user_id']}
        filtered = [member for member in members if member in visible]
        return {'ok': True, 'members': filtered,
                'response_metadata': {'next_cursor': metadata.get('next_cursor', '')}}

    async def _dispatch(self, request):
        if not isinstance(request, dict) or request.get('v') != 1:
            raise ValueError()
        binding = self.config['bindings'].get(request.get('binding_id'))
        if binding is None:
            raise ValueError()
        if request.get('operation') == 'auth_test' and set(request) == {
                'v', 'operation', 'binding_id'}:
            return await self._auth(binding)
        if request.get('operation') == 'conversations_members' and set(request) == {
                'v', 'operation', 'binding_id', 'cursor', 'limit'}:
            return await self._members(binding, request['cursor'], request['limit'])
        raise ValueError()

    async def _handle(self, reader, writer):
        try:
            if not self._client_allowed(writer):
                writer.close()
                await writer.wait_closed()
                return
            raw = await asyncio.wait_for(reader.readline(), timeout=5)
            if not raw.endswith(b'\n') or len(raw) > MAX_WIRE_BYTES:
                raise ValueError()
            data = await self._dispatch(json.loads(raw))
            response = {'ok': True, 'data': data}
        except Exception:
            response = {'ok': False, 'error': 'slack_runtime_identity_unavailable'}
        encoded = json.dumps(response, separators=(',', ':')).encode() + b'\n'
        if len(encoded) <= MAX_WIRE_BYTES:
            writer.write(encoded)
            await writer.drain()
        writer.close()
        await writer.wait_closed()


def _native_inbound_blocked(adapter, config):
    """The Doers receiver must be the only ingress lane for each bound team channel.

    In this reviewed snapshot ``allowed_channels`` gates inbound channel events but
    does not gate ``SlackAdapter.send``. ``ignored_channels`` cannot be used because
    it suppresses outbound delivery too.
    """
    getter = getattr(adapter, '_slack_allowed_channels', None)
    if not callable(getter):
        return False
    allowed = getter()
    return bool(allowed) and all(
        binding['channel_id'] not in allowed for binding in config['bindings'].values())


def register(ctx):
    def wire(_native, adapter):
        global _bridge
        config = _config(adapter)
        if config is None:
            return
        if (not callable(getattr(adapter, '_get_client', None))
                or not _native_inbound_blocked(adapter, config)):
            raise ValueError('unsupported Hermes Slack adapter')
        if _bridge is None:
            _bridge = _Bridge(adapter, config)
            asyncio.get_running_loop().create_task(_bridge.start())
        else:
            _bridge.update_adapter(adapter, config)

    ctx.register_platform_handler('slack', wire)
