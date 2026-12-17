#!/usr/bin/env python3
"""Encrypted off-host copy of Doers local backups.

push: takes the newest valid local backup, streams it as tar through
`age -R` (only public recipients live on the server) into `rclone rcat`, then
checks the remote size and records a receipt next to the local backups.

fetch: run away from the server, with the private age identity. Streams the
object back through `age -d`, extracts it safely and runs the same restore
verification as `backup.py --verify`.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import threading

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup  # noqa: E402

RECEIPTS = "offsite"
REMOTE_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*:[A-Za-z0-9_./-]*")
OBJECT_SUFFIX = ".tar.age"


class OffsiteError(Exception):
    pass


def latest_backup(destination):
    """Newest backup folder whose manifest and files are valid."""
    candidates = sorted((name for name in os.listdir(destination)
                         if backup.STAMP_PATTERN.fullmatch(name)), reverse=True)
    for name in candidates:
        try:
            with backup.open_directory(destination / name) as fd:
                stamp, artifacts = backup.read_backup(fd)
        except (backup.BackupError, OSError, ValueError):
            continue
        if stamp == name:
            return name, artifacts
    raise OffsiteError("nenhum backup local válido encontrado")


def remote_object(remote, stamp):
    if not REMOTE_PATTERN.fullmatch(remote):
        raise OffsiteError("remoto inválido; use NOME:caminho")
    return remote.rstrip("/") + "/" + stamp + OBJECT_SUFFIX


def rclone_cmd(args, *rest):
    command = [args.rclone]
    if args.rclone_config:
        command += ["--config", str(args.rclone_config)]
    return command + list(rest)


def write_tar(folder, stamp, artifacts, sink):
    # A broken pipe means age failed; its exit status reports the failure.
    try:
        with tarfile.open(fileobj=sink, mode="w|") as archive:
            for name in [backup.MANIFEST, *(item.file for item in artifacts)]:
                with backup.open_regular(folder / name) as stream:
                    info = tarfile.TarInfo(f"{stamp}/{name}")
                    info.size = os.fstat(stream.fileno()).st_size
                    info.mode = 0o600
                    archive.addfile(info, stream)
    except BrokenPipeError:
        pass
    finally:
        try:
            sink.close()
        except BrokenPipeError:
            pass


def relay(source, sink, digest, counter):
    try:
        for block in iter(lambda: source.read(backup.CHUNK_SIZE), b""):
            digest.update(block)
            counter[0] += len(block)
            sink.write(block)
    except BrokenPipeError:
        pass
    finally:
        try:
            sink.close()
        except BrokenPipeError:
            pass


def push(args):
    destination = args.destination.resolve()
    stamp, artifacts = latest_backup(destination)
    receipts = destination / RECEIPTS
    receipt = receipts / f"{stamp}.json"
    if receipt.exists():
        print(f"já enviado {stamp}")
        return
    target = remote_object(args.remote, stamp)
    if not args.recipients.is_file():
        raise OffsiteError("arquivo de destinatários age ausente")

    age = subprocess.Popen([args.age, "--encrypt", "-R", str(args.recipients)],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    upload = subprocess.Popen(rclone_cmd(args, "rcat", target), stdin=subprocess.PIPE)
    digest, counter = hashlib.sha256(), [0]
    writer = threading.Thread(target=write_tar, args=(destination / stamp, stamp, artifacts, age.stdin))
    mover = threading.Thread(target=relay, args=(age.stdout, upload.stdin, digest, counter))
    writer.start()
    mover.start()
    writer.join()
    mover.join()
    if age.wait() != 0 or upload.wait() != 0:
        raise OffsiteError("falha ao cifrar ou enviar o backup")

    listing = subprocess.run(rclone_cmd(args, "lsjson", "--stat", target),
                             capture_output=True, text=True, check=False)
    try:
        remote_size = json.loads(listing.stdout)["Size"]
    except (ValueError, KeyError, TypeError):
        raise OffsiteError("não consegui confirmar o objeto enviado") from None
    if listing.returncode != 0 or remote_size != counter[0]:
        raise OffsiteError("tamanho no destino diverge do enviado")

    receipts.mkdir(mode=0o700, exist_ok=True)
    record = {"backup": stamp, "object": target, "size": counter[0], "sha256": digest.hexdigest()}
    with backup.create_private_file(receipt) as stream:
        stream.write((json.dumps(record, indent=2) + "\n").encode())
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps(record))


def safe_extract(stream, into):
    stamps = set()
    with tarfile.open(fileobj=stream, mode="r|") as archive:
        for member in archive:
            relative = PurePosixPath(member.name)
            if (len(relative.parts) != 2 or not member.isfile()
                    or not backup.STAMP_PATTERN.fullmatch(relative.parts[0])
                    or relative.parts[1] in (".", "..") or "/" in relative.parts[1]):
                raise OffsiteError("entrada insegura no objeto restaurado")
            stamps.add(relative.parts[0])
            folder = into / relative.parts[0]
            folder.mkdir(mode=0o700, exist_ok=True)
            with archive.extractfile(member) as source, \
                    backup.create_private_file(folder / relative.parts[1]) as output:
                shutil.copyfileobj(source, output)
    if len(stamps) != 1:
        raise OffsiteError("o objeto deve conter exatamente um backup")
    return into / stamps.pop()


def fetch(args):
    if not REMOTE_PATTERN.fullmatch(args.object) or not args.object.endswith(OBJECT_SUFFIX):
        raise OffsiteError("objeto remoto inválido")
    args.into.mkdir(mode=0o700, exist_ok=True)
    download = subprocess.Popen(rclone_cmd(args, "cat", args.object), stdout=subprocess.PIPE)
    age = subprocess.Popen([args.age, "--decrypt", "-i", str(args.identity)],
                           stdin=download.stdout, stdout=subprocess.PIPE)
    download.stdout.close()
    try:
        folder = safe_extract(age.stdout, args.into)
    finally:
        age.stdout.close()
        failed = age.wait() != 0 or download.wait() != 0
    if failed:
        raise OffsiteError("falha ao baixar ou decifrar o objeto")
    backup.verify_backup(folder)
    print(f"restauração verificada {folder.name}")


def main():
    parser = argparse.ArgumentParser(description="Cópia externa cifrada dos backups Doers")
    parser.add_argument("--age", default="age")
    parser.add_argument("--rclone", default="rclone")
    parser.add_argument("--rclone-config", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    send = commands.add_parser("push", help="envia o backup local mais novo")
    send.add_argument("--destination", type=Path, required=True)
    send.add_argument("--recipients", type=Path, required=True)
    send.add_argument("--remote", required=True)
    get = commands.add_parser("fetch", help="baixa, decifra e verifica um objeto")
    get.add_argument("--object", required=True)
    get.add_argument("--identity", type=Path, required=True)
    get.add_argument("--into", type=Path, required=True)
    args = parser.parse_args()

    os.umask(0o077)
    try:
        (push if args.command == "push" else fetch)(args)
    except (OffsiteError, backup.BackupError) as error:
        print(f"Erro — {error}", file=sys.stderr)
        return 1
    except (OSError, ValueError, tarfile.TarError):
        print("Erro — falha de acesso ao backup ou ao destino", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
