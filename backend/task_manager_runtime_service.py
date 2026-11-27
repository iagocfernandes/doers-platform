"""Identity-fixed AF_UNIX listeners for organization task-manager policy."""
import argparse
import json
import os
from pathlib import Path
import socket
import socketserver
import stat
import struct
from threading import Thread

from backend.hermes import SourceError
from backend.integration_configuration_service import private_database, private_path
from backend.operations import BrokerError
from backend.organization_task_manager_policy import (
    OrganizationTaskManagerPolicy, TaskManagerRuntimeBroker, canonical_uuid, checked_profile,
)


MAX_DIRECTORY_BYTES = 65536
MAX_REQUEST_BYTES = 16384


def checked_runtime_directory(value):
    if (not isinstance(value, dict) or set(value) != {'directory_revision', 'complete', 'organizations'} or
            type(value['complete']) is not bool or not isinstance(value['organizations'], list) or
            not 1 <= len(value['organizations']) <= 64):
        raise ValueError('Invalid task-manager runtime directory')
    revision = canonical_uuid(value['directory_revision'])
    organizations, sockets, identities = [], set(), set()
    for organization in value['organizations']:
        if (not isinstance(organization, dict) or set(organization) != {'organization_id', 'agents'} or
                not isinstance(organization['agents'], list) or not 1 <= len(organization['agents']) <= 128):
            raise ValueError('Invalid task-manager runtime directory')
        org_id, agents = canonical_uuid(organization['organization_id']), []
        for agent in organization['agents']:
            if (not isinstance(agent, dict) or
                    set(agent) != {'agent_id', 'profiles', 'socket', 'peer_uid'} or
                    not isinstance(agent['profiles'], list) or not 1 <= len(agent['profiles']) <= 32 or
                    'default' not in agent['profiles'] or len(set(agent['profiles'])) != len(agent['profiles']) or
                    type(agent['peer_uid']) is not int or agent['peer_uid'] < 0):
                raise ValueError('Invalid task-manager runtime agent')
            agent_id = canonical_uuid(agent['agent_id'])
            profiles = [checked_profile(profile) for profile in agent['profiles']]
            path = private_path(agent['socket'])
            if path.name != 'broker.sock' or len(str(path)) > 107 or path in sockets:
                raise ValueError('Invalid task-manager runtime socket')
            identity = (org_id, agent_id)
            if identity in identities:
                raise ValueError('Duplicate task-manager runtime identity')
            identities.add(identity); sockets.add(path)
            agents.append({'agent_id': agent_id, 'profiles': profiles,
                           'socket': str(path), 'peer_uid': agent['peer_uid']})
        organizations.append({'organization_id': org_id, 'agents': agents})
    return {'directory_revision': revision, 'complete': value['complete'],
            'organizations': organizations}


def load_runtime_directory(filename):
    path = private_path(filename)
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > MAX_DIRECTORY_BYTES:
            raise ValueError('Invalid task-manager runtime directory file')
        with os.fdopen(descriptor, 'rb', closefd=False) as stream:
            raw = stream.read(MAX_DIRECTORY_BYTES + 1)
        if len(raw) > MAX_DIRECTORY_BYTES:
            raise ValueError('Invalid task-manager runtime directory file')
        return checked_runtime_directory(json.loads(raw))
    finally:
        os.close(descriptor)


class RuntimePolicyUnixServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path, broker, peer_uid):
        self.broker, self.peer_uid = broker, peer_uid
        socket_path = private_path(path)
        socket_path.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
        if socket_path.parent.is_symlink() or not socket_path.parent.is_dir():
            raise ValueError('Invalid task-manager runtime socket directory')
        socket_path.parent.chmod(0o750)
        if socket_path.exists() or socket_path.is_symlink():
            raise ValueError('Task-manager runtime socket occupied')
        super().__init__(str(socket_path), self.Handler)
        socket_path.chmod(0o660)

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.request.settimeout(12)
            if hasattr(socket, 'SO_PEERCRED'):
                _pid, uid, _gid = struct.unpack(
                    '3i', self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if uid != self.server.peer_uid:
                    return
            try:
                raw = self.rfile.readline(MAX_REQUEST_BYTES + 1)
                if len(raw) > MAX_REQUEST_BYTES or not raw.endswith(b'\n'):
                    raise BrokerError('invalid_change', 400)
                payload = json.loads(raw)
                if not isinstance(payload, dict):
                    raise BrokerError('invalid_change', 400)
                result = {'data': self.server.broker.request(**payload)}
            except SourceError as error:
                result = {'error': {'code': error.code, 'status': getattr(error, 'status', 503)}}
            except Exception:
                result = {'error': {'code': 'broker_unavailable', 'status': 503}}
            self.wfile.write(json.dumps(result, separators=(',', ':')).encode() + b'\n')

    def server_close(self):
        path = Path(self.server_address)
        super().server_close()
        if path.exists() and path.is_socket():
            path.unlink()


def configured_servers(authority, directory):
    directory = checked_runtime_directory(directory)
    revision, servers = directory['directory_revision'], []
    try:
        for organization in directory['organizations']:
            org_id = organization['organization_id']
            authority.configure_runtime_directory(
                org_id, revision, [agent['agent_id'] for agent in organization['agents']],
                complete=directory['complete'])
            for agent in organization['agents']:
                broker = TaskManagerRuntimeBroker(
                    authority, org_id, agent['agent_id'], agent['profiles'], revision)
                servers.append(RuntimePolicyUnixServer(
                    agent['socket'], broker, agent['peer_uid']))
        return servers
    except Exception:
        for server in servers:
            server.server_close()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', required=True)
    parser.add_argument('--database', required=True)
    args = parser.parse_args()
    os.umask(0o077)
    directory = load_runtime_directory(args.directory)
    authority = OrganizationTaskManagerPolicy(private_database(private_path(args.database)))
    servers = configured_servers(authority, directory)
    threads = [Thread(target=server.serve_forever, daemon=True) for server in servers]
    try:
        for thread in threads: thread.start()
        for thread in threads: thread.join()
    finally:
        for server in servers:
            server.shutdown(); server.server_close()
        authority.close()


if __name__ == '__main__':
    main()
