"""Private AF_UNIX listener. One process owns each Communication database."""

import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import socketserver
import sqlite3
from threading import Lock

from fastapi import HTTPException

from backend.communication_transport import (
    CommunicationManifest, ERRORS, PROTOCOL, READ_OPERATIONS, REQUEST_LIMIT, chat_error, peer_uid,
)
from backend.office_chat import OfficeChat
from backend.operations import MAX_MESSAGE


class CommunicationServer(socketserver.ThreadingUnixStreamServer):
    # Drain accepted calls before releasing ownership of the store.
    daemon_threads = False

    def __init__(self, manifest, route, store):
        self.manifest = manifest
        self.route = route
        self.store = store
        self._config_lock = Lock()
        self._last_config = None
        self.sync_configuration()
        super().__init__(str(route.socket_path), CommunicationHandler)

    def sync_configuration(self):
        with self._config_lock:
            version = self.manifest.load()
            if version == self._last_config:
                return self.store.service_info()
            route = version.route(self.route.organization_id)
            enabled = route == self.route and self.route.organization_id in version.pilot_orgs
            info = self.store.configure(version.generation, enabled)
            self._last_config = version
            return info

    def service_actions(self):
        # A pending long poll must observe a manifest change even without a new RPC.
        try:
            self.sync_configuration()
        except (HTTPException, sqlite3.Error):
            pass


class CommunicationHandler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(2)
        route = self.server.route
        try:
            if peer_uid(self.request) not in route.allowed_peer_uids:
                return
            raw = self.rfile.readline(REQUEST_LIMIT + 1)
            if not raw.endswith(b'\n') or len(raw) > REQUEST_LIMIT:
                raise chat_error('invalid_request')
            dto = json.loads(raw)
            result = {'data': self.dispatch(route, dto)}
        except HTTPException as exc:
            code = exc.detail.get('code') if isinstance(exc.detail, dict) else None
            result = {'error': code if code in ERRORS else 'transport_unavailable'}
        except (ValueError, TypeError, KeyError, AttributeError):
            result = {'error': 'invalid_request'}
        except sqlite3.Error:
            result = {'error': 'transport_unavailable'}
        except OSError:
            return
        try:
            raw = json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode() + b'\n'
            self.wfile.write(raw if len(raw) <= MAX_MESSAGE else b'{"error":"transport_unavailable"}\n')
        except OSError:
            pass

    def dispatch(self, route, dto):
        if (dto.get('protocol') != PROTOCOL or dto.get('organization_id') != route.organization_id or
                dto.get('partition_id') != route.partition_id):
            raise chat_error('not_found')
        fields = {'operation', 'protocol', 'organization_id', 'partition_id'}
        operation = dto['operation']
        info = self.server.sync_configuration()
        if operation == 'chat_service_info' and dto.keys() == fields:
            return info
        if (operation not in READ_OPERATIONS or dto.keys() != fields | {'actor', 'gate_generation', 'args'} or
                not isinstance(dto['args'], dict)):
            raise chat_error('invalid_request')
        result = self.server.store.request(operation, dto['actor'], dto['gate_generation'], **dto['args'])
        fresh = self.server.sync_configuration()
        if not fresh['enabled']:
            raise chat_error('module_disabled')
        if info['gate_generation'] != fresh['gate_generation']:
            raise chat_error('resync_required')
        self.server.store.verify_access(dto['actor'], dto['gate_generation'], result['access_revision'])
        return result


@contextmanager
def communication_listener(manifest, route, *, poll_wait=8, prepare=None):
    if (os.geteuid() != route.service_uid or not route.socket_path.parent.is_dir() or
            route.socket_path.exists() or route.socket_path.is_symlink()):
        raise ValueError('Invalid Communication listener')
    # The lock survives process exit as a file and prevents concurrent listeners
    # even when a changed manifest points another socket at this database.
    lock_path = route.database_path.with_suffix(route.database_path.suffix + '.lock')
    lock_fd = os.open(lock_path, os.O_NOFOLLOW | os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(lock_fd, 'rb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        store = OfficeChat(route.database_path, route.organization_id, route.partition_id, poll_wait=poll_wait)
        try:
            if prepare:
                prepare(store)
            with CommunicationServer(manifest, route, store) as server:
                try:
                    route.socket_path.chmod(0o660)
                    yield server
                finally:
                    route.socket_path.unlink(missing_ok=True)
        finally:
            store.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', default=os.environ.get('DOERS_COMMUNICATION_ROUTES_FILE'), type=Path)
    parser.add_argument('--partition', required=True)
    args = parser.parse_args()
    os.umask(0o077)
    if args.manifest is None:
        parser.error('Provide --manifest or DOERS_COMMUNICATION_ROUTES_FILE')
    manifest = CommunicationManifest(args.manifest)
    route = next((route for route in manifest.load().routes if route.partition_id == args.partition), None)
    if route is None:
        parser.error('Unknown Communication partition')
    with communication_listener(manifest, route) as server:
        server.serve_forever(poll_interval=0.2)


if __name__ == '__main__':
    main()
