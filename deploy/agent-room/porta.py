"""Liga o ssh do Hermes ao socket da sala e corta a conexão quando ela já enviou o limite de bytes.

    python3 -I porta.py <socket> <limite>

Roda no servidor, fora da sala, com o usuário do Hermes. Um processo só: ao sair, os dois lados fecham.
"""
import os
import socket
import sys
import threading


def send(room):
    """Do ssh para a sala. Quando o ssh fecha, a conexão acabou."""
    try:
        while data := os.read(0, 65536):
            room.sendall(data)
    except OSError:
        pass
    os._exit(0)


def main(path, limit):
    room = socket.socket(socket.AF_UNIX)
    room.connect(path)
    threading.Thread(target=send, args=(room,), daemon=True).start()
    try:
        while limit and (data := room.recv(min(65536, limit))):
            limit -= len(data)
            while data:
                data = data[os.write(1, data):]
    except OSError:
        pass
    os._exit(0)


if __name__ == '__main__':
    main(sys.argv[1], int(sys.argv[2]))
