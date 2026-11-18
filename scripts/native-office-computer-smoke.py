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


def control_smoke(home, xenv):
    """Observe the RFB click and key with a separate X11 client; never print the input or screen."""
    import ctypes as c
    from unittest.mock import patch
    from uuid import uuid4
    from backend.office_computer_control import ComputerControl
    from backend.operations import BrokerError
    from tools.bot_desktop import lease

    x11 = c.CDLL('libX11.so.6')
    for name, result, args in (
        ('XOpenDisplay', c.c_void_p, [c.c_char_p]),
        ('XDefaultRootWindow', c.c_ulong, [c.c_void_p]),
        ('XSelectInput', c.c_int, [c.c_void_p, c.c_ulong, c.c_long]),
        ('XSetInputFocus', c.c_int, [c.c_void_p, c.c_ulong, c.c_int, c.c_ulong]),
        ('XSync', c.c_int, [c.c_void_p, c.c_int]),
        ('XCheckMaskEvent', c.c_int, [c.c_void_p, c.c_long, c.c_void_p]),
        ('XLookupKeysym', c.c_ulong, [c.c_void_p, c.c_int]),
        ('XCloseDisplay', c.c_int, [c.c_void_p]),
    ):
        fn = getattr(x11, name)
        fn.restype, fn.argtypes = result, args
    with patch.dict(os.environ, {'XAUTHORITY': xenv['XAUTHORITY']}):
        client = x11.XOpenDisplay(xenv['DISPLAY'].encode())
    if not client:
        raise RuntimeError('The fixture X11 input observer could not connect')
    control = ComputerControl(home, home.parent)
    try:
        root = x11.XDefaultRootWindow(client)
        masks = 1 | 4  # KeyPressMask and ButtonPressMask
        x11.XSelectInput(client, root, masks)
        x11.XSetInputFocus(client, root, 0, 0)
        x11.XSync(client, 0)
        grant = control.request('operator', 'acquire', {'request_id': str(uuid4())})
        handle = {'control_id': grant['control_id']}
        try:
            lease.assert_agent_may_act()
        except lease.HumanHasControl:
            pass
        else:
            raise RuntimeError('Hermes did not pause native tool access during takeover')
        for seq, event in enumerate(({'type':'click','x':2500,'y':5000,'button':'left'},
                                     {'type':'key','key':'k','modifiers':[]}), 1):
            control.request('operator', 'input', handle | {'seq': seq, 'event': event})
        received = []
        deadline = time.monotonic() + 2
        raw = (c.c_long * 24)()  # sizeof(XEvent) from Xlib.h
        while len(received) < 2 and time.monotonic() < deadline:
            if x11.XCheckMaskEvent(client, masks, c.byref(raw)):
                typ = c.cast(raw, c.POINTER(c.c_int))[0]
                received.append((typ, x11.XLookupKeysym(c.byref(raw), 0) if typ == 2 else None))
            else:
                time.sleep(.01)
        if received != [(4, None), (2, ord('k'))]:
            raise RuntimeError('The X11 observer did not receive the bounded mouse and keyboard events')
        control.request('operator', 'release', handle)
        lease.assert_agent_may_act()
        try:
            control.request('operator', 'input', handle | {'seq': 3, 'event': event})
        except BrokerError as exc:
            if exc.code != 'computer_control_lost':
                raise
        else:
            raise RuntimeError('An old session was able to drive after handback')
    finally:
        control.close()
        x11.XCloseDisplay(client)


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
            control_smoke(home, xenv)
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
    print('Verified native Xvnc frames, human takeover, mouse and key input, handback and shutdown')


if __name__ == '__main__':
    main()
