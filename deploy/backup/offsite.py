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
import errno
import sqlite3
import zlib
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile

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
            with backup.open_directory(name, dir_fd=destination) as fd:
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


def wrapper(stamp, name, size):
    info = tarfile.TarInfo(f'{stamp}/{name}')
    info.size = size
    info.mode = 0o600
    return info


def write_tar(folder, stamp, artifacts, sink):
    with tarfile.open(fileobj=sink, mode="w|") as archive:
        for name in [backup.MANIFEST, *(item.file for item in artifacts)]:
            with backup.open_regular(name, dir_fd=folder) as stream:
                info = wrapper(stamp, name, os.fstat(stream.fileno()).st_size)
                archive.addfile(info, stream)


def capacity(args):
    import progressive
    if args.manifest:
        return progressive.estimate(args, wrapper)

    policy = progressive.read_policy(args.sqlite_policy)
    with backup.open_source_directory(args.folder.absolute()) as folder:
        with backup.open_regular(backup.MANIFEST, dir_fd=folder) as source:
            stamp, artifacts = progressive.read_manifest(source, policy)
        if stamp != args.folder.name or set(os.listdir(folder)) != {backup.MANIFEST, *(a.file for a in artifacts)}:
            raise OffsiteError('inventário local divergente')
        args.object = 'local:' + stamp + OBJECT_SUFFIX
        # Replay the actual sender locally. Close the reader before joining on rejection.
        read_fd, write_fd = os.pipe()
        with ThreadPoolExecutor(max_workers=1) as pool, os.fdopen(read_fd, 'rb') as reader:
            def produce():
                with os.fdopen(write_fd, 'wb') as sink:
                    write_tar(folder, stamp, artifacts, sink)
            writer = pool.submit(produce)
            report = progressive.verify(reader, args, policy)
            writer.result()
    del report['backup']
    return dict(verified=True, **report)


def relay(source, sink):
    # Close both ends even on error so neither subprocess waits for us.
    with source, sink:
        return backup.fingerprint(source, sink)


def push(args):
    with backup.open_source_directory(args.destination.absolute()) as destination:
        fcntl.flock(destination, fcntl.LOCK_EX)
        push_locked(args, destination)


def push_locked(args, destination):
    stamp, artifacts = latest_backup(destination)
    receipt = f"{stamp}.json"
    try:
        with backup.open_directory(RECEIPTS, dir_fd=destination) as receipts, \
                backup.open_regular(receipt, dir_fd=receipts):
            pass
    except FileNotFoundError:
        pass
    else:
        print(f"já enviado {stamp}")
        return
    target = remote_object(args.remote, stamp)
    if not args.recipients.is_file():
        raise OffsiteError("arquivo de destinatários age ausente")

    with backup.open_directory(stamp, dir_fd=destination) as folder, \
            subprocess.Popen([args.age, "--encrypt", "-R", str(args.recipients)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE) as age, \
            subprocess.Popen(rclone_cmd(args, "rcat", target), stdin=subprocess.PIPE) as upload, \
            ThreadPoolExecutor(max_workers=1) as pool:
        assert age.stdin is not None and age.stdout is not None and upload.stdin is not None
        mover = pool.submit(relay, age.stdout, upload.stdin)
        with age.stdin:
            write_tar(folder, stamp, artifacts, age.stdin)
        size, digest = mover.result()
    if age.returncode or upload.returncode or not size:
        raise OffsiteError("falha ao cifrar ou enviar o backup")

    listing = subprocess.run(rclone_cmd(args, "lsjson", "--stat", target),
                             capture_output=True, text=True, check=False)
    try:
        remote_size = json.loads(listing.stdout)["Size"]
    except (ValueError, KeyError, TypeError):
        raise OffsiteError("não consegui confirmar o objeto enviado") from None
    if listing.returncode != 0 or remote_size != size:
        raise OffsiteError("tamanho no destino diverge do enviado")

    try:
        os.mkdir(RECEIPTS, mode=0o700, dir_fd=destination)
    except FileExistsError:
        pass
    record = {"backup": stamp, "object": target, "size": size, "sha256": digest}
    with backup.open_directory(RECEIPTS, dir_fd=destination) as receipts:
        temp = f".{stamp}.{os.urandom(8).hex()}.tmp"
        with backup.create_private_file(temp, dir_fd=receipts) as stream:
            stream.write((json.dumps(record, indent=2) + "\n").encode())
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, receipt, src_dir_fd=receipts, dst_dir_fd=receipts)
    print(json.dumps(record))


def safe_extract(stream, into):
    stamps = set()
    with backup.open_source_directory(into.absolute()) as root, tarfile.open(fileobj=stream, mode="r|") as archive:
        for member in archive:
            relative = PurePosixPath(member.name)
            if (not backup.safe_path(member.name) or len(relative.parts) != 2 or member.linkname
                    or member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE)
                    or not backup.STAMP_PATTERN.fullmatch(relative.parts[0])
                    or relative.parts[1] in (".", "..") or "/" in relative.parts[1]):
                raise OffsiteError("entrada insegura no objeto restaurado")
            stamp, name = relative.parts
            if not stamps:
                os.mkdir(stamp, mode=0o700, dir_fd=root)
                stamps.add(stamp)
            if stamp not in stamps:
                raise OffsiteError("objeto com backups misturados")
            source = archive.extractfile(member)
            if source is None:
                raise OffsiteError("arquivo ausente no objeto restaurado")
            with source, backup.open_directory(stamp, dir_fd=root) as folder, \
                    backup.create_private_file(name, dir_fd=folder) as output:
                shutil.copyfileobj(source, output)
    if len(stamps) != 1:
        raise OffsiteError("o objeto deve conter exatamente um backup")
    return into / stamps.pop()


def fetch(args):
    if not REMOTE_PATTERN.fullmatch(args.object) or not args.object.endswith(OBJECT_SUFFIX):
        raise OffsiteError("objeto remoto inválido")
    with backup.open_source_directory(args.into.absolute().parent) as parent:
        if args.progressive:
            import progressive
            policy = progressive.read_policy(args.sqlite_policy)
            progressive.check_space(parent, args.budget_bytes, args.reserve_bytes, 0)
        try:
            os.mkdir(args.into.absolute().name, mode=0o700, dir_fd=parent)
        except FileExistsError:
            with backup.open_directory(args.into.absolute().name, dir_fd=parent):
                pass
    download = subprocess.Popen(rclone_cmd(args, "cat", args.object), stdout=subprocess.PIPE)
    assert download.stdout is not None
    try:
        age = subprocess.Popen([args.age, "--decrypt", "-i", str(args.identity)],
                               stdin=download.stdout, stdout=subprocess.PIPE)
    except OSError:
        download.stdout.close()
        download.wait()
        raise
    download.stdout.close()
    try:
        if args.progressive:
            report = progressive.verify(age.stdout, args, policy)
        else:
            folder = safe_extract(age.stdout, args.into)
    finally:
        age.stdout.close()
        failed = (age.wait(), download.wait()) != (0, 0)
    if failed:
        raise OffsiteError("falha ao baixar ou decifrar o objeto")
    if args.progressive:
        print(json.dumps(report))
        return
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
    get.add_argument('--progressive', action='store_true', help='ensaio por arquivo, sem reter restauração')
    plan = commands.add_parser('capacity', help='estima origens ou verifica artefatos sem transferência')
    source = plan.add_mutually_exclusive_group(required=True)
    source.add_argument('--manifest', type=Path)
    source.add_argument('--folder', type=Path)
    plan.add_argument('--into', type=Path, required=True)
    for command in (get, plan):
        command.add_argument('--capacity-class', choices=('standard', 'expanded'))
        command.add_argument('--sqlite-policy', type=Path, help='JSON externo de bancos obrigatórios no ensaio')
        command.add_argument('--budget-bytes', type=int, help='limite temporário do ensaio')
        command.add_argument('--reserve-bytes', type=int, help='espaço livre a preservar')
    args = parser.parse_args()
    if args.command in ('fetch', 'capacity'):
        if args.command == 'capacity' and args.manifest and args.sqlite_policy:
            parser.error('--sqlite-policy exige artefatos')
        if args.command == 'capacity' or args.progressive:
            if min(args.budget_bytes or 0, args.reserve_bytes or 0) <= 0:
                parser.error('ensaio exige --budget-bytes e --reserve-bytes positivos')
        elif args.capacity_class:
            parser.error('--capacity-class exige --progressive')
        elif args.sqlite_policy is not None:
            parser.error('--sqlite-policy exige --progressive')
        elif args.budget_bytes is not None or args.reserve_bytes is not None:
            parser.error('orçamento e reserva exigem --progressive')

    os.umask(0o077)
    try:
        if args.command == 'capacity':
            print(json.dumps(capacity(args)))
        else:
            (push if args.command == "push" else fetch)(args)
    except (OffsiteError, backup.BackupError) as error:
        detail = error
        if args.command == 'capacity':
            import progressive
            if not isinstance(error, progressive.CapacityError):
                detail = 'capacidade não verificada'
        print(f"Erro — {detail}", file=sys.stderr)
        return 1
    except (OSError, EOFError, ValueError, tarfile.TarError, sqlite3.Error, zlib.error) as error:
        detail = ('sem espaço em disco (ENOSPC)' if getattr(error, 'errno', None) == errno.ENOSPC
                  else 'backup inválido ou falha de acesso ao backup ou ao destino')
        print(f'Erro — {detail}', file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
