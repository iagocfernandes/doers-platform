"""One human driver on the bound local Bot Screen. The Hermes lease fences native tools."""
import hashlib
import os
from pathlib import Path
import re
import secrets
import socket
import sqlite3
import stat
import struct
import sys
import threading
import time
from uuid import UUID

from backend.office_computer import checked_display, owned
from backend.operations import BrokerError

CONTROL_OPERATION = 'office_computer_control'
ACTIONS = {'acquire', 'release', 'heartbeat', 'input'}
IDLE_SECONDS = 30
SESSION_SECONDS = 15 * 60
MAX_INPUT_BATCH = 32
MODIFIERS = {'Shift': 0xffe1, 'Control': 0xffe3, 'Alt': 0xffe9, 'Meta': 0xffeb}
KEYS = {'Enter': 0xff0d, 'Tab': 0xff09, 'Backspace': 0xff08, 'Delete': 0xffff,
        'Escape': 0xff1b, 'Home': 0xff50, 'End': 0xff57, 'PageUp': 0xff55, 'PageDown': 0xff56,
        'ArrowLeft': 0xff51, 'ArrowUp': 0xff52, 'ArrowRight': 0xff53, 'ArrowDown': 0xff54,
        **{f'F{i}': 0xffbd + i for i in range(1, 13)}}


def invalid():
    return BrokerError('invalid_change', 400)


def lost():
    return BrokerError('computer_control_lost', 409)


def keysyms(event):
    key, mods = event.get('key'), event.get('modifiers')
    if (set(event) != {'type', 'key', 'modifiers'} or not isinstance(key, str) or
            not isinstance(mods, list) or len(mods) > 4 or
            any(not isinstance(m, str) or m not in MODIFIERS for m in mods) or len(mods) != len(set(mods))):
        raise invalid()
    sym = KEYS.get(key)
    if sym is None:
        if len(key) != 1 or not key.isprintable():
            raise invalid()
        cp = ord(key)
        sym = cp if cp <= 255 else 0x01000000 | cp
    return [MODIFIERS[m] for m in mods] + [sym]


def event_bytes(event, width, height):
    if isinstance(event, dict) and event.get('type') == 'batch':
        events = event.get('events')
        if set(event) != {'type', 'events'} or not isinstance(events, list) or not 1 <= len(events) <= MAX_INPUT_BATCH:
            raise invalid()
        return b''.join(single_event_bytes(item, width, height) for item in events)
    return single_event_bytes(event, width, height)


def single_event_bytes(event, width, height):
    if not isinstance(event, dict):
        raise invalid()
    if event.get('type') == 'key':
        keys = keysyms(event)
        return b''.join(struct.pack('>BBHI', 4, down, 0, k)
                        for down, order in ((1, keys), (0, reversed(keys))) for k in order)
    if event.get('type') == 'click' and set(event) == {'type', 'x', 'y', 'button'}:
        value, masks = event['button'], {'left': 1, 'middle': 2, 'right': 4}
    elif event.get('type') == 'scroll' and set(event) == {'type', 'x', 'y', 'direction'}:
        value, masks = event['direction'], {'up': 8, 'down': 16}
    else:
        raise invalid()
    if not isinstance(value, str) or value not in masks or any(type(event[k]) != int or not 0 <= event[k] <= 10000 for k in ('x', 'y')):
        raise invalid()
    x, y = (round(event[k] * (n - 1) / 10000) for k, n in (('x', width), ('y', height)))
    return b''.join(struct.pack('>BBHH', 5, mask, x, y) for mask in (0, masks[value], 0))


def validate_control(action, body):
    if not isinstance(action, str) or action not in ACTIONS or not isinstance(body, dict):
        raise invalid()
    if action == 'acquire':
        request_id = body.get('request_id')
        if set(body) != {'request_id'} or not isinstance(request_id, str):
            raise invalid()
        try:
            parsed = UUID(request_id)
        except ValueError:
            raise invalid() from None
        if str(parsed) != request_id or parsed.version != 4:
            raise invalid()
        return
    fields = {'control_id', 'seq', 'event'} if action == 'input' else {'control_id'}
    if (set(body) != fields or not isinstance(body['control_id'], str) or
            not re.fullmatch(r'[a-zA-Z0-9_-]{43}', body['control_id'])):
        raise invalid()
    if action == 'input':
        if type(body['seq']) != int or not 1 <= body['seq'] <= 2**31-1:
            raise invalid()
        event_bytes(body['event'], 1, 1)


def read_exact(stream, count):
    data = bytearray()
    while len(data) < count:
        chunk = stream.recv(count - len(data))
        if not chunk:
            raise ConnectionError()
        data.extend(chunk)
    return bytes(data)


class NativeDesktop:
    def __init__(self, home):
        if not sys.platform.startswith('linux') or os.environ.get('HERMES_HOME') != str(home):
            raise BrokerError('computer_unavailable')
        from tools.bot_desktop import lease
        self.home, self.lease = home, lease

    def _safe_lease(self):
        state = self.home / 'bot-desktop'
        if self.home.resolve(strict=True) != self.home or not owned(self.home, stat.S_ISDIR) or not owned(state, stat.S_ISDIR):
            raise BrokerError('computer_unavailable')
        for filename in ('lease.json', 'lease.lock', 'lease.json.tmp'):
            path = state / filename
            if os.path.lexists(path) and not owned(path, stat.S_ISREG):
                raise BrokerError('computer_unavailable')

    def connect(self):
        _, _, pid = checked_display(self.home)
        stream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            stream.settimeout(1)
            stream.connect(str(self.home / 'bot-desktop' / 'rfb.sock'))
            if struct.unpack('3i', stream.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[:2] != (pid, os.geteuid()):
                raise ConnectionError()
            if read_exact(stream, 12) != b'RFB 003.008\n':
                raise ConnectionError()
            stream.sendall(b'RFB 003.008\n')
            choices = read_exact(stream, 1)[0]
            if 1 not in read_exact(stream, choices):
                raise ConnectionError()
            stream.sendall(b'\x01')
            if read_exact(stream, 4) != bytes(4):
                raise ConnectionError()
            stream.sendall(b'\x01')  # Shared ClientInit keeps other viewers connected.
            header = read_exact(stream, 24)
            width, height = struct.unpack('>HH', header[:4])
            name_size = int.from_bytes(header[20:], 'big')
            if not width or not height or name_size > 4096:
                raise ConnectionError()
            read_exact(stream, name_size)
            return stream, (pid, width, height)
        except BaseException:
            stream.close()
            raise

    def take(self, viewer):
        self._safe_lease()
        stream, display = self.connect()
        stream.close()
        native = self.lease
        def claim(current):
            # Public acquire forcibly evicts another viewer. Compare and claim in Hermes' own flock.
            if current.holder != native.AGENT:
                raise BrokerError('computer_control_busy', 409)
            current.holder, current.viewer_id = native.HUMAN, viewer
            current.since, current.reason = time.time(), ''
            return True
        held = native._transition(str(self.home), claim)
        return held.epoch, display

    def use(self, viewer, epoch, expected_display, deadline, event=None):
        self._safe_lease()
        native = self.lease
        stream, display = self.connect()
        with stream, native._locked(native._path(str(self.home))):
            held = native.get(str(self.home))
            if (held.holder != native.HUMAN or held.viewer_id != viewer or held.epoch != epoch or
                    display != expected_display or time.monotonic() >= deadline):
                raise lost()
            if event is not None:
                stream.sendall(event_bytes(event, *display[1:]))

    def release(self, viewer, epoch=None):
        self._safe_lease()
        current = self.lease.release(viewer, profile_key=str(self.home), epoch=epoch)
        return current.holder == self.lease.AGENT


class ComputerControl:
    """The single private broker owns the viewer heartbeat and durable crash-recovery record."""
    def __init__(self, home, state_dir, desktop=NativeDesktop):
        self.home, self.desktop_factory = home, desktop
        self.path = Path(state_dir) / 'computer-control.sqlite'
        self.lock = threading.RLock()
        self.closed = False
        self.desktop = self.session = self.timer = self.guard = None
        if self.path.exists():
            self._schedule(0)  # Reconcile an interrupted grant, even before another viewer arrives.

    def _database(self):
        # A concurrent or replacement broker must never recover another live broker's grant.
        if self.guard is None:
            import fcntl
            fd = os.open(self.path.with_suffix('.lock'), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                os.close(fd)
                raise BrokerError('computer_control_busy', 409) from None
            except BaseException:
                os.close(fd)
                raise
            self.guard = fd
        db = sqlite3.connect(self.path, isolation_level=None)
        self.path.chmod(0o600)
        db.execute('CREATE TABLE IF NOT EXISTS grants (request_id TEXT PRIMARY KEY, viewer TEXT, epoch INTEGER)')
        return db

    def _recover(self, db):
        for request_id, viewer, epoch in db.execute('SELECT request_id, viewer, epoch FROM grants WHERE viewer IS NOT NULL'):
            if not isinstance(viewer, str) or not re.fullmatch(r'doers-[0-9a-f]{64}', viewer):
                raise BrokerError('computer_unavailable')
            if self.desktop is None:
                self.desktop = self.desktop_factory(self.home)
            self.desktop.release(viewer, epoch)
            db.execute('UPDATE grants SET viewer=NULL WHERE request_id=?', (request_id,))

    def _schedule(self, delay):
        if self.timer:
            self.timer.cancel()
        self.timer = threading.Timer(delay, self._watchdog)
        self.timer.daemon = True
        self.timer.start()

    def _watchdog(self):
        with self.lock:
            if self.closed:
                return
            try:
                if self.session and self.session['deadline'] > time.monotonic():
                    self._schedule(self.session['deadline'] - time.monotonic())
                    return
                self._finish()
            except Exception:
                self._schedule(2)

    def close(self):
        with self.lock:
            self.closed = True
            try:
                if self.guard is not None and (self.session or self.path.exists()):
                    self._finish()
            finally:
                if self.timer:
                    self.timer.cancel()
                if self.guard is not None:
                    os.close(self.guard)
                    self.guard = None

    def _finish(self):
        db = None
        try:
            s = self.session
            returned = True
            if s:
                s['deadline'] = 0
                returned = self.desktop.release(s['viewer'], s['epoch'])
            db = self._database()
            if s:
                db.execute('UPDATE grants SET viewer=NULL WHERE request_id=?', (s['request_id'],))
                self.session = None
            else:
                self._recover(db)
            if self.timer:
                self.timer.cancel()
                self.timer = None
            return returned
        except Exception:
            self._schedule(2)
            raise
        finally:
            if db is not None:
                db.close()

    def _acquire(self, actor, request_id):
        if self.session:
            raise BrokerError('computer_control_busy', 409)
        db = self._database()
        try:
            self._recover(db)
            self.desktop = self.desktop_factory(self.home)
            handle = secrets.token_urlsafe(32)
            viewer = 'doers-' + secrets.token_hex(32)  # Never expose Hermes' capability through HTTP.
            try:
                db.execute('INSERT INTO grants(request_id, viewer) VALUES (?,?)', (request_id, viewer))
            except sqlite3.IntegrityError:
                raise lost() from None
            # Write ahead of the native transition, so a killed broker can always return this lease.
            self._schedule(IDLE_SECONDS)
            epoch, display = self.desktop.take(viewer)
            db.execute('UPDATE grants SET epoch=? WHERE request_id=?', (epoch, request_id))
            now = time.monotonic()
            self.session = dict(actor=actor, handle=hashlib.sha256(handle.encode()).digest(), request_id=request_id,
                                viewer=viewer, epoch=epoch, display=display, seq=0,
                                deadline=now + IDLE_SECONDS, maximum=now + SESSION_SECONDS)
            return {'control_id': handle, 'expires_in': IDLE_SECONDS}
        finally:
            db.close()

    def request(self, actor, action, body):
        validate_control(action, body)
        with self.lock:
            try:
                if self.closed:
                    raise lost()
                if self.session and self.session['deadline'] <= time.monotonic():
                    self._finish()
                if action == 'acquire':
                    return self._acquire(actor, body['request_id'])
                s = self.session
                if not s or s['actor'] != actor or not secrets.compare_digest(s['handle'], hashlib.sha256(body['control_id'].encode()).digest()):
                    raise lost()
                if action == 'release':
                    if not self._finish():
                        raise lost()
                    return {'ok': True}
                if action == 'input':
                    if body['seq'] != s['seq'] + 1:
                        raise lost()
                    s['seq'] = body['seq']  # Consume before writing. Never repeat an ambiguous event.
                try:
                    self.desktop.use(s['viewer'], s['epoch'], s['display'], s['deadline'], body.get('event'))
                except Exception:
                    self._finish()
                    raise
                s['deadline'] = min(time.monotonic() + IDLE_SECONDS, s['maximum'])
                return {'expires_in': max(0, round(s['deadline'] - time.monotonic()))} if action == 'heartbeat' else {'ok': True}
            except BrokerError:
                raise
            except Exception:
                self._schedule(2)
                raise BrokerError('computer_unavailable') from None
