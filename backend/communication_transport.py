"""Versioned organization routes and authenticated Unix transport for Communication."""

import ctypes
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import socket
import struct
from threading import Lock
from uuid import UUID

from fastapi import HTTPException

from backend.communication_gate import communication_pilot_enabled
from backend.operations import MAX_MESSAGE
from backend.platform import failure

PROTOCOL = 1
REQUEST_LIMIT = 16 * 1024
MANIFEST_LIMIT = 1024 * 1024
READ_OPERATIONS = frozenset({
    'chat_context', 'chat_events', 'chat_list_channels', 'chat_read_messages', 'chat_list_members',
})
ERRORS = {
    'module_disabled': (404, 'Comunicação indisponível neste espaço.'),
    'not_found': (404, 'Recurso não disponível para esta conta.'),
    'transport_unavailable': (503, 'Comunicação temporariamente indisponível. Tente novamente.'),
    'resync_required': (409, 'A comunicação mudou. Abra uma projeção atualizada.'),
    'invalid_request': (422, 'Confira os parâmetros da consulta.'),
    'permission_denied': (403, 'Sua conta permite apenas consultar este espaço.'),
}


def chat_error(code):
    status, message = ERRORS[code]
    return failure(status, code, message)


def uuid_text(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError('Invalid UUID')
    return value


def absolute_path(value):
    if not isinstance(value, str):
        raise ValueError('Invalid path')
    path = Path(value)
    if not path.is_absolute() or '\0' in value or '..' in path.parts or path == path.parent:
        raise ValueError('Invalid path')
    return path.resolve()


def valid_uid(value):
    return type(value) is int and 0 <= value < 2**32 - 1


@dataclass(frozen=True)
class CommunicationRoute:
    organization_id: str
    partition_id: str
    database_path: Path
    socket_path: Path
    service_uid: int
    allowed_peer_uids: frozenset[int]

    @classmethod
    def parse(cls, row):
        org = uuid_text(row['organization_id'])
        part = row['partition_id']
        service = row['service_uid']
        peers = row['allowed_peer_uids']
        if (set(row) != {'organization_id', 'partition_id', 'database_path', 'socket_path',
                         'service_uid', 'allowed_peer_uids'} or
                not isinstance(part, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,79}', part) or
                not valid_uid(service) or not isinstance(peers, list) or not peers or
                not all(map(valid_uid, peers)) or len(peers) != len(set(peers))):
            raise ValueError('Invalid Communication route')
        return cls(org, part, absolute_path(row['database_path']), absolute_path(row['socket_path']),
                   service, frozenset(peers))


@dataclass(frozen=True)
class ManifestVersion:
    generation: int
    pilot_orgs: frozenset[str]
    routes: tuple[CommunicationRoute, ...]

    def route(self, org_id):
        return next((route for route in self.routes if route.organization_id == org_id), None)


class CommunicationManifest:
    def __init__(self, path):
        self.path = absolute_path(os.fspath(path))
        self._version = None
        self._lock = Lock()

    def load(self):
        with self._lock:
            try:
                with self.path.open('rb') as file:
                    raw = file.read(MANIFEST_LIMIT + 1)
                if len(raw) > MANIFEST_LIMIT:
                    raise ValueError()
                data = json.loads(raw)
                generation = data['generation']
                if (set(data) != {'protocol', 'generation', 'pilot_orgs', 'routes'} or
                        type(data['protocol']) is not int or data['protocol'] != PROTOCOL or
                        type(generation) is not int or not 1 <= generation < 2**63 or
                        not isinstance(data['routes'], list) or not isinstance(data['pilot_orgs'], list)):
                    raise ValueError()
                orgs = frozenset(map(uuid_text, data['pilot_orgs']))
                if len(orgs) != len(data['pilot_orgs']):
                    raise ValueError()
                routes = tuple(sorted(map(CommunicationRoute.parse, data['routes']), key=lambda route: route.organization_id))
                for key in ('organization_id', 'partition_id', 'database_path', 'socket_path'):
                    if len({getattr(route, key) for route in routes}) != len(routes):
                        raise ValueError()
                if {route.database_path for route in routes} & {route.socket_path for route in routes}:
                    raise ValueError()
                version = ManifestVersion(generation, orgs, routes)
                if self._version and (generation < self._version.generation or
                                      generation == self._version.generation and version != self._version):
                    raise ValueError()
                self._version = version
                return version
            except (OSError, ValueError, TypeError, KeyError, RuntimeError):
                raise chat_error('transport_unavailable') from None


def peer_uid(stream):
    if hasattr(socket, 'SO_PEERCRED'):
        _, uid, _ = struct.unpack('3i', stream.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        return uid
    if hasattr(stream, 'getpeereid'):
        uid, _ = stream.getpeereid()
        return uid
    # macOS does not expose getpeereid on all Python builds.
    getpeereid = getattr(ctypes.CDLL(None, use_errno=True), 'getpeereid', None)
    if getpeereid is None:
        raise OSError('Unix peer credentials unavailable')
    uid, gid = ctypes.c_uint(), ctypes.c_uint()
    if getpeereid(stream.fileno(), ctypes.byref(uid), ctypes.byref(gid)) != 0:
        raise OSError(ctypes.get_errno(), 'Unix peer credentials unavailable')
    return uid.value


class CommunicationClient:
    operation_timeouts = {'chat_events': 12}

    def __init__(self, manifest=None):
        self.manifest = manifest
        self._manifest_lock = Lock()

    def version(self):
        with self._manifest_lock:
            if self.manifest is None:
                path = os.environ.get('DOERS_COMMUNICATION_ROUTES_FILE')
                if path is None:
                    return None
                try:
                    self.manifest = CommunicationManifest(path)
                except ValueError:
                    raise chat_error('transport_unavailable') from None
            return self.manifest.load()

    def pilot_enabled(self, organization_id):
        version = self.version()
        return organization_id in version.pilot_orgs if version else communication_pilot_enabled(organization_id)

    def _route(self, organization_id):
        version = self.version()
        enabled = organization_id in version.pilot_orgs if version else communication_pilot_enabled(organization_id)
        if not enabled:
            raise chat_error('module_disabled')
        route = version.route(organization_id) if version else None
        if route is None:
            raise chat_error('transport_unavailable')
        return version, route

    def _rpc(self, route, operation, **args):
        dto = {'protocol': PROTOCOL, 'organization_id': route.organization_id,
               'partition_id': route.partition_id, 'operation': operation, **args}
        try:
            raw = json.dumps(dto, separators=(',', ':')).encode() + b'\n'
            if len(raw) > REQUEST_LIMIT:
                raise chat_error('invalid_request')
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
                stream.settimeout(self.operation_timeouts.get(operation, 2))
                stream.connect(str(route.socket_path))
                if peer_uid(stream) != route.service_uid:
                    raise ValueError('Unexpected listener UID')
                stream.sendall(raw)
                with stream.makefile('rb') as source:
                    response = source.readline(MAX_MESSAGE + 1)
            if not response.endswith(b'\n') or len(response) > MAX_MESSAGE:
                raise ValueError('Invalid response')
            result = json.loads(response)
            if 'error' in result:
                raise chat_error(result['error'])
            if not isinstance(result['data'], dict):
                raise ValueError('Invalid response')
            return result['data']
        except HTTPException:
            raise
        except (OSError, ValueError, TypeError, KeyError):
            raise chat_error('transport_unavailable') from None

    def _service_info(self, version, route):
        info = self._rpc(route, 'chat_service_info')
        if (info.get('protocol') != PROTOCOL or info.get('organization_id') != route.organization_id or
                info.get('partition_id') != route.partition_id or
                info.get('config_generation') != version.generation or
                type(info.get('gate_generation')) is not int or info['gate_generation'] < 1):
            raise chat_error('transport_unavailable')
        if info.get('enabled') is not True:
            raise chat_error('module_disabled')
        return info

    def request(self, organization_id, actor, operation, *, revalidate=None, **args):
        if operation not in READ_OPERATIONS:
            raise chat_error('invalid_request')
        version, route = self._route(organization_id)
        generation = self._service_info(version, route)['gate_generation']
        try:
            result = self._rpc(route, operation, actor=actor, gate_generation=generation, args=args)
        except HTTPException as exc:
            if exc.detail.get('code') == 'module_disabled':
                # If the organization is still in the pilot, the old listener may
                # have closed because the manifest moved or removed its route.
                _version, current_route = self._route(organization_id)
                if current_route != route:
                    raise chat_error('transport_unavailable') from None
            raise
        if revalidate and revalidate() != actor:
            raise chat_error('resync_required')
        fresh_version, fresh_route = self._route(organization_id)
        if fresh_route != route:
            raise chat_error('resync_required')
        fresh = self._service_info(fresh_version, route)
        if fresh['gate_generation'] != generation or result.get('gate_generation') != generation:
            raise chat_error('resync_required')
        return result
