"""Private Doers controls for the WhatsApp instance already owned by Fazenda."""

import base64
from datetime import datetime, timezone
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import stat
import struct
import threading
import time
from uuid import UUID
import zlib


SESSION = Path('/channel/session')
BRIDGE_PORT = 18871
MAX_FRAME = 320 * 1024
MAX_WORKERS = 8
IO_TIMEOUT = 3
COMMAND_LIMIT = 1024
COMMAND_TTL = 30 * 60
QR_TTL_MS = 45_000
SCOPE_KEYS = ('organization_id', 'agent_id', 'profile_id')
REQUEST_KEYS = {*SCOPE_KEYS, 'operation', 'actor_id'}
POLICY_KEYS = {'senders', 'groups', 'direct_messages', 'group_mode'}
POLICY_IDS = {'senders': re.compile(r'[0-9]{5,20}@(s\.whatsapp\.net|lid)'),
              'groups': re.compile(r'[0-9]{5,30}@g\.us')}
SVG = re.compile(r'<svg xmlns="http://www\.w3\.org/2000/svg" viewBox="0 0 ([0-9]{2,3}) \1">'
                 r'<path fill="white" d="M0 0h\1v\1H0z"/><path fill="black" d="([^"]+)"/></svg>')
MODULE = re.compile(r'M([0-9]{1,3}) ([0-9]{1,3})h1v1h-1z')


class RequestError(Exception):
    def __init__(self, code, status):
        super().__init__(code)
        self.code = code
        self.status = status


def canonical_uuid(value):
    return isinstance(value, str) and len(value) == 36 and str(UUID(value)) == value


def encode(value, *, sort_keys=False):
    return json.dumps(value, sort_keys=sort_keys, separators=(',', ':'), allow_nan=False).encode('ascii')


def digest(value):
    return hashlib.sha256(encode(value, sort_keys=True)).hexdigest()


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def policy_fields(value, *, stored=False):
    """Project only the editable native policy fields and validate all writes."""
    keys = POLICY_KEYS | {'finance'} if stored else POLICY_KEYS
    if (not isinstance(value, dict) or not POLICY_KEYS <= value.keys() <= keys
            or value['group_mode'] != 'mention_or_reply' or type(value['direct_messages']) is not bool):
        raise ValueError('invalid policy')

    policy = {key: value[key] for key in ('group_mode', 'direct_messages')}
    for kind, pattern in POLICY_IDS.items():
        rows = value[kind]
        if not isinstance(rows, list) or len(rows) > 100:
            raise ValueError('invalid entries')
        ids = set()
        policy[kind] = []
        for row in rows:
            if (not isinstance(row, dict) or not {'id', 'enabled'} <= row.keys() <= {'id', 'name', 'enabled'}
                    or not isinstance(row['id'], str) or not pattern.fullmatch(row['id'])
                    or type(row['enabled']) is not bool or not stored and row['id'] in ids):
                raise ValueError('invalid entry')
            name = row.get('name', '')
            if stored and name in (None, False):
                name = ''
            if not isinstance(name, str) or len(name) > 100:
                raise ValueError('invalid name')
            ids.add(row['id'])
            policy[kind].append({'id': row['id'], 'name': name, 'enabled': row['enabled']})
    return policy


def credentials_state():
    """Only inspect the established native session and retain no credential contents."""
    directories = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    uid = os.geteuid()
    try:
        try:
            parent = os.open(SESSION.parent, directories)
        except FileNotFoundError:
            return 'invalid'
        try:
            parent_info = os.fstat(parent)
            if parent_info.st_uid != uid or parent_info.st_mode & 0o022:
                return 'invalid'
            session = os.open(SESSION.name, directories, dir_fd=parent)
        finally:
            os.close(parent)
        try:
            session_info = os.fstat(session)
            if session_info.st_uid != uid or session_info.st_mode & 0o022:
                return 'invalid'
            descriptor = os.open('creds.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=session)
        finally:
            os.close(session)
        with os.fdopen(descriptor, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != uid or info.st_mode & 0o022 or info.st_nlink != 1:
                return 'invalid'
            raw = stream.read(65_537)
        if len(raw) > 65_536:
            return 'invalid'
        credentials = json.loads(raw)
        registered = credentials.get('registered', False)
        identity = credentials.get('me')
        jid = identity.get('id') if isinstance(identity, dict) else None
        if type(registered) is not bool or identity is not None and not (isinstance(jid, str) and 0 < len(jid) <= 128):
            return 'invalid'
        return 'paired' if registered or jid else 'unpaired'
    except FileNotFoundError:
        return 'missing'
    except (OSError, ValueError, AttributeError, RecursionError):
        return 'invalid'


def bridge_connected():
    connection = http.client.HTTPConnection('127.0.0.1', BRIDGE_PORT, timeout=0.75)
    try:
        connection.request('GET', '/health')
        response = connection.getresponse()
        raw = response.read(8193)
        if response.status != 200 or len(raw) > 8192:
            return False
        health = json.loads(raw)
        return (health.get('session') == str(SESSION) and health.get('status') == 'connected'
                and health.get('authenticated', True) is True)
    except (OSError, ValueError, AttributeError, RecursionError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def bridge_port_in_use():
    """A stopped wrapper may have left its bridge listening on the fixed port."""
    try:
        with socket.create_connection(('127.0.0.1', BRIDGE_PORT), timeout=0.25):
            return True
    except ConnectionRefusedError:
        return False
    except OSError:
        return True


def png_chunk(name, data):
    content = name + data
    return struct.pack('!I', len(data)) + content + struct.pack('!I', zlib.crc32(content))


def qr_png(svg):
    """Rasterize only the two fixed paths emitted by Fazenda's channel.mjs."""
    match = SVG.fullmatch(svg) if isinstance(svg, str) and len(svg) <= 600_000 else None
    if match is None:
        raise ValueError('invalid QR image')
    size, path = int(match[1]), match[2]
    if not 29 <= size <= 185 or (size - 29) % 4:
        raise ValueError('invalid QR size')
    modules = [bytearray([255]) * size for _ in range(size)]
    cursor = 0
    for point in MODULE.finditer(path):
        x, y = int(point[1]), int(point[2])
        if (point.start() != cursor or not 4 <= x < size - 4 or not 4 <= y < size - 4
                or modules[y][x] == 0):
            raise ValueError('invalid QR module')
        modules[y][x] = 0
        cursor = point.end()
    if cursor != len(path):
        raise ValueError('invalid QR path')

    scale = 4
    width = size * scale
    scanlines = b''.join((b'\x00' + b''.join(bytes([shade]) * scale for shade in row)) * scale for row in modules)
    png = (b'\x89PNG\r\n\x1a\n' + png_chunk(b'IHDR', struct.pack('!IIBBBBB', width, width, 8, 0, 0, 0, 0))
           + png_chunk(b'IDAT', zlib.compress(scanlines)) + png_chunk(b'IEND', b''))
    if len(png) > 196_608:
        raise ValueError('invalid QR image size')
    return 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')


class Control:
    def __init__(self, channel, organization_id, agent_id):
        if not all(map(canonical_uuid, (organization_id, agent_id))):
            raise ValueError('invalid deployment identity')
        self.channel = channel
        self.scope = dict(zip(SCOPE_KEYS, (organization_id, agent_id, 'default')))
        self.commands = {}  # Keys, payload hashes and safe results only.

    def request(self, data):
        if not isinstance(data, dict) or not REQUEST_KEYS <= data.keys():
            raise RequestError('invalid_change', 400)
        if any(data[key] != expected for key, expected in self.scope.items()):
            raise RequestError('not_found', 404)
        operation = data['operation']
        extras = data.keys() - REQUEST_KEYS
        include_qr = data.get('include_qr', False)
        try:
            if not canonical_uuid(data['actor_id']):
                raise ValueError('invalid actor')
            if operation == 'integration_status':
                if not extras <= {'include_qr'} or type(include_qr) is not bool:
                    raise ValueError('invalid status parameters')
            elif operation == 'whatsapp_connect':
                if (not {'idempotency_key'} <= extras <= {'idempotency_key', 'include_qr'}
                        or not canonical_uuid(data['idempotency_key']) or type(include_qr) is not bool):
                    raise ValueError('invalid connect parameters')
            elif operation == 'fazenda_whatsapp_policy':
                if not extras:
                    return self.policy_response()
                if (extras != {'idempotency_key', 'revision', 'policy'} or not canonical_uuid(data['idempotency_key'])
                        or not isinstance(data['revision'], str) or not re.fullmatch(r'[a-f0-9]{64}', data['revision'])):
                    raise ValueError('invalid policy parameters')
                policy = policy_fields(data['policy'])
            else:
                raise RequestError('not_found', 404)
        except ValueError:
            raise RequestError('invalid_change', 400) from None

        if operation == 'whatsapp_connect':
            self.command(data, operation, self.connect)
        elif operation == 'fazenda_whatsapp_policy':
            self.command(data, (operation, data['revision'], policy), lambda: self.save_policy(data['revision'], policy))
            return self.policy_response()
        return dict(self.scope, integrations=[self.status(include_qr)])

    def command(self, data, payload, action):
        key = (data['actor_id'], data['idempotency_key'])
        fingerprint = digest(payload)
        with self.channel.lock:
            now = time.monotonic()
            while self.commands and next(iter(self.commands.values()))[0] <= now:
                self.commands.pop(next(iter(self.commands)))
            previous = self.commands.get(key)
            if previous is not None:
                _, original, error = previous
                if fingerprint != original:
                    raise RequestError('idempotency_conflict', 409)
                if error:
                    raise RequestError(*error)
                return
            if len(self.commands) >= COMMAND_LIMIT:
                raise RequestError('pending_command', 409)
            error = None
            try:
                action()
            except RequestError as exc:
                error = (exc.code, exc.status)
            except Exception:
                error = ('service_unavailable', 503)
            self.commands[key] = (now + COMMAND_TTL, fingerprint, error)
            if error:
                raise RequestError(*error)

    def connect(self):
        process = self.channel.process
        if process is not None and process.poll() is None:
            return
        if bridge_port_in_use() or credentials_state() == 'invalid':
            raise RequestError('integration_unavailable', 503)
        self.channel.connect()

    def current_policy(self):
        try:
            return policy_fields(self.channel.policy(), stored=True)
        except (OSError, ValueError, RecursionError):
            raise RequestError('service_unavailable', 503) from None

    def policy_response(self):
        with self.channel.lock:
            policy = self.current_policy()
        return dict(self.scope, revision=digest(policy), policy=policy)

    def save_policy(self, revision, policy):
        current = self.current_policy()
        if digest(current) != revision:
            raise RequestError('stale_revision', 409)
        if policy != current:
            self.channel.set_policy(policy)

    def status(self, include_qr):
        expires, image = None, None
        state, reason = 'disconnected', None
        with self.channel.lock:
            process = self.channel.process
            alive = process is not None and process.poll() is None
            native = self.channel.value
            native_state = native.get('state')
            now = time.time()
            if not alive and native_state in {'starting', 'reconnecting', 'connected', 'qr'}:
                state, reason = 'error', 'bridge_unavailable'
            elif alive and native_state in {'starting', 'reconnecting', 'disconnected'}:
                state = 'connecting'
            elif native_state in {'reauthentication_required', 'error'}:
                state = 'error'
                reason = 'native_passkey_required' if native.get('code') == 'passkey_required' else 'connection_failed'
            elif alive and native_state == 'qr':
                deadline = native.get('expires_at')
                if type(deadline) is not int or deadline - now * 1000 > QR_TTL_MS:
                    state, reason = 'error', 'bridge_unavailable'
                elif deadline <= now * 1000:
                    state = 'connecting'
                elif include_qr:
                    try:
                        image = qr_png(native.get('qr_svg'))
                    except ValueError:
                        state, reason = 'error', 'bridge_unavailable'
                    else:
                        if deadline > time.time() * 1000 and process.poll() is None:
                            state, expires = 'qr_pending', stamp(deadline / 1000)
                        else:
                            state, image = 'connecting', None
                else:
                    state = 'connecting'

        if alive and native_state == 'connected':
            verified = bridge_connected() and credentials_state() == 'paired'
            with self.channel.lock:
                confirmed = verified and self.channel.process is process and process.poll() is None and self.channel.value is native
            state, reason = ('connected', None) if confirmed else ('error', 'bridge_unavailable')

        return dict(id='whatsapp', configured=True, state=state, reason_code=reason,
                    observed_at=stamp(time.time()), expires_at=expires, qr_data_url=image,
                    can_connect=not alive and state != 'connected', can_disconnect=False)


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('duplicate keys')
    return result


def frame(stream):
    received = bytearray()
    deadline = time.monotonic() + IO_TIMEOUT
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or len(received) >= MAX_FRAME:
            raise ValueError('invalid frame')
        stream.settimeout(remaining)
        chunk = stream.recv(min(16384, MAX_FRAME - len(received)))
        if not chunk:
            raise ValueError('incomplete frame')
        received.extend(chunk)
        if b'\n' in chunk:
            if received.count(b'\n') != 1 or received[-1] != 10:
                raise ValueError('invalid frame')
            return json.loads(received.decode('utf-8'), object_pairs_hook=unique_keys)


def dispatch(stream, control, peer_uid):
    if struct.unpack('3i', stream.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))[1] != peer_uid:
        return
    try:
        try:
            data = frame(stream)
        except (ValueError, RecursionError):
            raise RequestError('invalid_change', 400) from None
        reply = {'data': control.request(data)}
    except RequestError as exc:
        reply = {'error': {'code': exc.code, 'status': exc.status}}
    except (OSError, TimeoutError):
        return
    except Exception:
        reply = {'error': {'code': 'service_unavailable', 'status': 503}}
    stream.settimeout(IO_TIMEOUT)
    stream.sendall(encode(reply) + b'\n')


def serve(channel, socket_path, *, organization_id, agent_id, peer_uid=999):
    """Bind inside the provisioned, runtime-owned setgid directory, then serve forever."""
    if not hasattr(socket, 'SO_PEERCRED') or type(peer_uid) is not int or peer_uid < 0:
        raise ValueError('Linux peer credentials required')
    control = Control(channel, organization_id, agent_id)
    path = Path(socket_path)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('invalid socket path')
    parent = path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.geteuid() or stat.S_IMODE(parent.st_mode) != 0o2750:
        raise ValueError('invalid socket directory')

    lock = os.open(path.with_name(path.name + '.lock'), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(lock)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != parent.st_uid or stat.S_IMODE(info.st_mode) != 0o600:
            raise ValueError('invalid listener lock')
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            existing = path.lstat()
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISSOCK(existing.st_mode) or (existing.st_uid, existing.st_gid) != (parent.st_uid, parent.st_gid):
                raise ValueError('invalid existing socket')
            path.unlink()

        workers = threading.BoundedSemaphore(MAX_WORKERS)

        def handle(stream):
            try:
                with stream:
                    dispatch(stream, control, peer_uid)
            except OSError:
                pass
            finally:
                workers.release()

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(path))
            try:
                info = path.lstat()
                if info.st_gid != parent.st_gid:
                    raise ValueError('invalid socket group')
                path.chmod(0o660)
                listener.listen(MAX_WORKERS)
                while True:
                    stream, _ = listener.accept()
                    if not workers.acquire(blocking=False):
                        stream.close()
                        continue
                    try:
                        threading.Thread(target=handle, args=(stream,), daemon=True).start()
                    except RuntimeError:
                        stream.close()
                        workers.release()
            finally:
                path.unlink(missing_ok=True)
    finally:
        os.close(lock)
