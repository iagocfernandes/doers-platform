"""Read-only JPEG snapshot of the bound Hermes Bot Screen."""
import base64
import binascii
from contextlib import redirect_stdout
import os
from pathlib import Path
import re
import socket
import stat
import struct
import subprocess
import sys
import threading
import time

from backend.operations import BrokerError

PROFILE_ID = 'default'
FRAME_OPERATION = 'office_computer_frame'
CAPABILITY_OPERATION = 'office_computer_capability'
MAX_FRAME_BYTES = 1024 * 1024
MAX_BASE64_BYTES = 4 * ((MAX_FRAME_BYTES + 2) // 3)
JPEG_DATA_PREFIX = 'data:image/jpeg;base64,'
FRAME_SIZE = (1440, 900)
FRAME_QUALITY = 88
FRAME_TIMEOUT = 4
FRAME_WAKE_TIMEOUT = 9
DESKTOP_ON_DEMAND = 'DOERS_DESKTOP_ON_DEMAND'


def decode_frame(value):
    if not isinstance(value, (str, bytes)) or len(value) > MAX_BASE64_BYTES:
        raise BrokerError('computer_unavailable')
    try:
        data = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise BrokerError('computer_unavailable') from None
    if len(data) > MAX_FRAME_BYTES or not data.startswith(b'\xff\xd8\xff') or not data.endswith(b'\xff\xd9'):
        raise BrokerError('computer_unavailable')
    return data


class HermesComputerFrame:
    def __init__(self):
        self.capture_lock = threading.Lock()
        self.worker = self.stream = None

    def _start(self, home):
        # Keep Xauthority and native image capture in a separate process.
        env = {key: os.environ[key] for key in ('HOME', 'LD_LIBRARY_PATH', DESKTOP_ON_DEMAND) if key in os.environ}
        env.update(HERMES_HOME=str(home), HERMES_DISABLE_LAZY_INSTALLS='1',
                   PYTHONPATH=os.pathsep.join(entry for entry in sys.path if Path(entry).is_absolute()))
        parent, child = socket.socketpair()
        try:
            with child:
                self.worker = subprocess.Popen([sys.executable, '-P', '-B', '-S',
                    '-m', 'backend.office_computer', str(home), str(child.fileno())],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    env=env, pass_fds=(child.fileno(),))
        except BaseException:
            parent.close()
            raise
        self.stream = parent

    def _stop(self):
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        if self.worker is not None:
            self.worker.kill()
            self.worker.wait()
            self.worker = None

    def close(self):
        with self.capture_lock:
            self._stop()

    def __call__(self, home):
        if not sys.platform.startswith('linux') or os.environ.get('HERMES_HOME') != str(home):
            raise BrokerError('computer_unavailable')
        if not self.capture_lock.acquire(timeout=0.25):
            raise BrokerError('computer_unavailable')
        try:
            if self.worker is None or self.worker.poll() is not None:
                self._stop()
                self._start(home)
            timeout = FRAME_WAKE_TIMEOUT if os.environ.get(DESKTOP_ON_DEMAND) == '1' else FRAME_TIMEOUT
            deadline = time.monotonic() + timeout
            self.stream.settimeout(timeout)
            self.stream.sendall(b'F')
            length = int.from_bytes(receive(self.stream, 4, deadline), 'big')
            if not length:
                raise BrokerError('computer_unavailable')
            if length > MAX_BASE64_BYTES:
                raise ConnectionError()
            data = receive(self.stream, length, deadline)
            decode_frame(data)
            return {'jpeg_base64': data.decode('ascii')}
        except (OSError, subprocess.SubprocessError):
            self._stop()
            raise BrokerError('computer_unavailable') from None
        finally:
            self.capture_lock.release()


def receive(stream, length, deadline):
    data = bytearray()
    while len(data) < length:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError()
        stream.settimeout(remaining)
        chunk = stream.recv(length - len(data))
        if not chunk:
            raise ConnectionError()
        data.extend(chunk)
    return bytes(data)


def owned(path, kind):
    info = path.lstat()
    return kind(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o022


def checked_display(home, *, wake=False):
    from hermes_constants import get_hermes_home
    from tools.bot_desktop import runtime, sandbox_host

    state = home / 'bot-desktop'
    if (home.resolve(strict=True) != home or get_hermes_home() != home or runtime.state_dir() != state or
            not owned(home, stat.S_ISDIR) or os.path.lexists(sandbox_host._marker())):
        raise BrokerError('computer_unavailable')
    if os.path.lexists(state) and not owned(state, stat.S_ISDIR):
        raise BrokerError('computer_unavailable')
    if wake and (not runtime._launcher_pid() or not runtime.published_env().get('DISPLAY')):
        # Only the bound, authorized frame worker wakes the desktop. Never launch a browser at boot.
        runtime.start(wait_seconds=6)
    if (not owned(state, stat.S_ISDIR) or not owned(state / 'rfb.sock', stat.S_ISSOCK) or
            any(not owned(state / name, stat.S_ISREG) for name in ('env', 'launcher.pid', 'Xauthority'))):
        raise BrokerError('computer_unavailable')

    launcher_pid = runtime._launcher_pid()  # Hermes also checks process birth time and liveness.
    published = runtime.published_env()
    display = re.fullmatch(r':([1-9][0-9]{0,2})', published.get('DISPLAY', ''))
    if (not launcher_pid or not display or published.get('XAUTHORITY') != str(state / 'Xauthority')):
        raise BrokerError('computer_unavailable')

    # Confirm the local X server is a child of this profile's live launcher. The abstract socket
    # works across systemd's PrivateTmp, and never resolves a host or a caller-supplied address.
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as x11:
        x11.settimeout(1)
        x11.connect('\x00/tmp/.X11-unix/X' + display[1])
        pid, uid, _ = struct.unpack('3i', x11.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != os.geteuid() or pid <= 1 or os.getpgid(pid) != launcher_pid:
            raise BrokerError('computer_unavailable')

    return launcher_pid, published, pid


def native_frame(home):
    from tools.bot_desktop import runtime, sandbox_host
    from tools.bot_desktop.thumbnail import thumbnail_data_url

    wake = os.environ.get(DESKTOP_ON_DEMAND) == '1'
    launcher_pid, published, _ = checked_display(home, wake=wake)
    frame = thumbnail_data_url(max_size=FRAME_SIZE, quality=FRAME_QUALITY)
    if (not isinstance(frame, str) or not frame.startswith(JPEG_DATA_PREFIX) or
            os.path.lexists(sandbox_host._marker()) or runtime._launcher_pid() != launcher_pid or
            runtime.published_env() != published):
        raise BrokerError('computer_unavailable')
    value = frame[len(JPEG_DATA_PREFIX):]
    decode_frame(value)
    if wake:
        runtime.touch_activity()
    return value


def serve_frames(home, stream):
    while stream.recv(1) == b'F':
        try:
            frame = native_frame(home).encode('ascii')
        except Exception:
            frame = b''
        stream.sendall(len(frame).to_bytes(4, 'big') + frame)


if __name__ == '__main__':
    try:
        home = Path(sys.argv[1])
        with redirect_stdout(sys.stderr):
            if len(sys.argv) == 3:
                with socket.socket(fileno=int(sys.argv[2])) as worker_stream:
                    serve_frames(home, worker_stream)
                sys.exit(0)
            value = native_frame(home)
        sys.stdout.write(value)
    except Exception:
        sys.exit(1)
