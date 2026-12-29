"""Liga o ssh do Hermes ao socket da sala e corta a conexão quando ela já enviou o limite de bytes.

    python3 -I porta.py <socket> <limite> [segundos]

Roda no servidor, fora da sala, com o usuário do Hermes. A sala pode trocar o socket, parar de ler ou não
fechar nunca: quando o ssh sai, o limite chega ou ela passa esse tempo (60) sem ler o que recebe, este processo sai também.
"""
from contextlib import suppress
import os
import select
import socket
import stat
import sys
import time

GONE = select.POLLHUP | select.POLLERR | select.POLLNVAL


def connect(path):
    """O próprio socket daquele caminho, nunca o destino de um link deixado no lugar dele."""
    room = socket.socket(socket.AF_UNIX)
    if hasattr(os, 'O_PATH'):
        descriptor = os.open(path, os.O_PATH | os.O_NOFOLLOW)
        path = f'/proc/self/fd/{descriptor}'
        found = os.fstat(descriptor)
    else:
        found = os.lstat(path)
    if not stat.S_ISSOCK(found.st_mode):
        raise SystemExit('A porta da sala não é um socket.')
    room.settimeout(10)  # Quem escuta pode nunca aceitar.
    room.connect(path)
    return room


def relay(room, limit, patience):
    up, down, moved = b'', b'', time.monotonic()
    for descriptor in (0, 1, room.fileno()):
        os.set_blocking(descriptor, False)
    while limit or down:
        wait = select.poll()
        # Mesmo sem interesse em ler, o poll avisa quando o ssh fecha.
        wait.register(0, 0 if up else select.POLLIN)
        wait.register(1, select.POLLOUT if down else 0)
        if up or not down:
            wait.register(room, (select.POLLOUT if up else 0) | (0 if down else select.POLLIN))
        ready = dict(wait.poll(1000 if up else None))
        if up and time.monotonic() - moved > patience:
            return
        asked, answered, inside = (ready.get(descriptor, 0) for descriptor in (0, 1, room.fileno()))
        if answered & GONE:
            return
        with suppress(BlockingIOError):
            if asked & select.POLLIN:
                up = os.read(0, 65536)
                if not up:
                    return
                moved = time.monotonic()
            elif asked & GONE:
                return
        with suppress(BlockingIOError):
            if up and inside & select.POLLOUT:
                up = up[room.send(up):]
                moved = time.monotonic()
        with suppress(BlockingIOError):
            if not down and inside & (select.POLLIN | GONE):
                down = room.recv(min(65536, limit))
                if not down:
                    return
                limit -= len(down)
        with suppress(BlockingIOError):
            if down and answered & select.POLLOUT:
                down = down[os.write(1, down):]


if __name__ == '__main__':
    with suppress(ConnectionError, TimeoutError):
        relay(connect(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 60)
