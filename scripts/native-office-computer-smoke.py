"""Opt-in Linux smoke with a private, synthetic Xvnc screen and real Hermes capture."""
import argparse
import io
import os
from pathlib import Path
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time


def wait_for_xvnc(server, number, rfb_socket):
    deadline = time.monotonic() + 8
    while server.poll() is None and time.monotonic() < deadline:
        if rfb_socket.is_socket():
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
                    stream.settimeout(0.25)
                    stream.connect(f'\x00/tmp/.X11-unix/X{number}')
                    pid, uid, _ = struct.unpack('3i', stream.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                    if (pid, uid) == (server.pid, os.geteuid()):
                        return
            except OSError:
                pass
        time.sleep(0.05)
    raise RuntimeError('The private Xvnc fixture did not start')


def capture_twice(source, xvnc, home):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.path.append(str(source))
    os.environ.update(HOME=str(home.parent), HERMES_HOME=str(home), HERMES_DISABLE_LAZY_INSTALLS='1')
    import psutil
    from PIL import Image
    from tools.bot_desktop import runtime
    from backend.office_computer import HermesComputerFrame, decode_frame, native_frame
    from backend.operations import BrokerError

    desktop = home / 'bot-desktop'
    desktop.mkdir(mode=0o700, parents=True)
    number = runtime._pick_display()
    display = f':{number}'
    authority = desktop / 'Xauthority'
    authority.touch(mode=0o600)
    rfb = desktop / 'rfb.sock'
    xenv = {'PATH': os.defpath, 'DISPLAY': display, 'XAUTHORITY': str(authority), 'HOME': os.environ['HOME']}
    cookie = f'add {display} MIT-MAGIC-COOKIE-1 {secrets.token_hex(16)}\n'
    subprocess.run(['xauth', '-q', '-f', str(authority), 'source', '-'], input=cookie, text=True,
                   check=True, timeout=2, env=xenv)
    command = [xvnc, display, '-geometry', '640x480', '-depth', '24', '-noreset', '-nolisten', 'tcp',
               '-auth', str(authority), '-rfbport', '-1', '-rfbunixpath', str(rfb), '-rfbunixmode', '0600',
               '-SecurityTypes', 'None']
    capture = HermesComputerFrame()
    with subprocess.Popen(command, env=xenv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, start_new_session=True) as server:
        try:
            wait_for_xvnc(server, number, rfb)
            (desktop / 'launcher.pid').write_text(f'{server.pid} {psutil.Process(server.pid).create_time()}\n')
            (desktop / 'env').write_text(f'DISPLAY={display}\nXAUTHORITY={authority}\n')
            for color, channel in (('#ff0000', 0), ('#0000ff', 2)):
                subprocess.run(['xsetroot', '-solid', color], check=True, timeout=2, env=xenv)
                try:
                    data = decode_frame(capture(home)['jpeg_base64'])
                except BrokerError:
                    native_frame(home)  # Expose the underlying error only for this disposable fixture.
                    raise
                with Image.open(io.BytesIO(data)) as screen:
                    if screen.format != 'JPEG' or screen.size != (640, 480):
                        raise RuntimeError('The worker did not return the native framebuffer dimensions')
                    pixel = screen.getpixel((320, 240))
                    if pixel[channel] < 240 or any(value > 15 for i, value in enumerate(pixel) if i != channel):
                        raise RuntimeError('The worker did not return the current Xvnc framebuffer')
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    server.kill()
    try:
        capture(home)
    except BrokerError as exc:
        if exc.code != 'computer_unavailable':
            raise
    else:
        raise RuntimeError('The worker returned an image after Xvnc stopped')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hermes-source', required=True, type=Path)
    source = parser.parse_args().hermes_source.resolve()
    xvnc = shutil.which('Xvnc') or shutil.which('Xtigervnc')
    if not sys.platform.startswith('linux') or not xvnc:
        parser.error('Use Linux with TigerVNC, xauth and xsetroot installed')
    if not (source / 'tools/bot_desktop/thumbnail.py').is_file():
        parser.error('Use a Hermes source checkout that provides the Bot Screen thumbnail')
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='doers-xvnc-', dir='/tmp') as temp:
        capture_twice(source, xvnc, Path(temp) / 'hermes')
    print('Captured two different native Xvnc frames and verified shutdown')


if __name__ == '__main__':
    main()
