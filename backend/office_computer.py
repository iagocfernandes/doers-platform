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

from backend.operations import BrokerError

PROFILE_ID = 'default'
FRAME_OPERATION = 'office_computer_frame'
CAPABILITY_OPERATION = 'office_computer_capability'
MAX_FRAME_BYTES = 1024 * 1024
MAX_BASE64_BYTES = 4 * ((MAX_FRAME_BYTES + 2) // 3)
JPEG_DATA_PREFIX = 'data:image/jpeg;base64,'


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

    def __call__(self, home):
        if not sys.platform.startswith('linux') or os.environ.get('HERMES_HOME') != str(home):
            raise BrokerError('computer_unavailable')
        if not self.capture_lock.acquire(blocking=False):
            raise BrokerError('computer_unavailable')
        try:
            # Keep the broker's managed Hermes site-packages, including PM's sealed interpreter setup.
            env = {key: os.environ[key] for key in ('HOME', 'LD_LIBRARY_PATH') if key in os.environ}
            env.update(HERMES_HOME=str(home), HERMES_DISABLE_LAZY_INSTALLS='1',
                       PYTHONPATH=os.pathsep.join(entry for entry in sys.path if Path(entry).is_absolute()))
            result = subprocess.run([sys.executable, '-P', '-B', '-S', '-m', 'backend.office_computer', str(home)],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    env=env, timeout=4, check=True)
            decode_frame(result.stdout)
            return {'jpeg_base64': result.stdout.decode('ascii')}
        except (OSError, subprocess.SubprocessError):
            raise BrokerError('computer_unavailable') from None
        finally:
            self.capture_lock.release()


def owned(path, kind):
    info = path.lstat()
    return kind(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o022


def checked_display(home):
    from hermes_constants import get_hermes_home
    from tools.bot_desktop import runtime, sandbox_host

    state = home / 'bot-desktop'
    if (home.resolve(strict=True) != home or get_hermes_home() != home or runtime.state_dir() != state or
            not owned(home, stat.S_ISDIR) or not owned(state, stat.S_ISDIR) or
            os.path.lexists(sandbox_host._marker()) or
            not owned(state / 'rfb.sock', stat.S_ISSOCK) or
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

    launcher_pid, published, _ = checked_display(home)
    frame = thumbnail_data_url()
    if (not isinstance(frame, str) or not frame.startswith(JPEG_DATA_PREFIX) or
            os.path.lexists(sandbox_host._marker()) or runtime._launcher_pid() != launcher_pid or
            runtime.published_env() != published):
        raise BrokerError('computer_unavailable')
    value = frame[len(JPEG_DATA_PREFIX):]
    decode_frame(value)
    return value


if __name__ == '__main__':
    try:
        with redirect_stdout(sys.stderr):
            value = native_frame(Path(sys.argv[1]))
        sys.stdout.write(value)
    except Exception:
        sys.exit(1)
