"""Read-only profile registry socket for integration services in a single Hermes binding."""
import json
import os
from pathlib import Path
import socket
import socketserver
import struct
import threading

from backend.hermes import SourceError


def start_registry(path, control, identity, peer_uids):
    path = Path(path)
    peers = frozenset(peer_uids)
    if (not path.is_absolute() or not peers or not hasattr(socket, 'SO_PEERCRED') or
            path.is_symlink() or (path.exists() and not path.is_socket())):
        raise ValueError('Invalid private profile registry socket')
    if path.exists():
        path.unlink()

    class RegistryHandler(socketserver.StreamRequestHandler):
        def handle(self):
            self.request.settimeout(2)
            _, uid, _ = struct.unpack('3i', self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if uid not in peers:
                return
            expected = dict(operation='profiles_integration_registry', organization_id=identity[0], agent_id=identity[1])
            try:
                raw = self.rfile.readline(1025)
                if len(raw) > 1024 or not raw.endswith(b'\n') or json.loads(raw) != expected:
                    response = {'error': {'code': 'not_found', 'status': 404}}
                else:
                    profiles = control.request('profiles_provider_registry', *identity)['profiles']
                    response = {'data': dict(organization_id=identity[0], agent_id=identity[1], profiles=profiles)}
            except (KeyError, OSError, ValueError, SourceError):
                response = {'error': {'code': 'profile_unavailable', 'status': 503}}
            self.wfile.write(json.dumps(response, separators=(',', ':')).encode() + b'\n')

    server = socketserver.UnixStreamServer(str(path), RegistryHandler)
    try:
        os.chmod(path, 0o660)
        threading.Thread(target=server.serve_forever, name='integration-profile-registry', daemon=True).start()
    except BaseException:
        server.server_close()
        raise
    return server
