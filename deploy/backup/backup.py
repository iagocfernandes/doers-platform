#!/usr/bin/env python3
"""Create and verify local Doers backups on Unix with Python's standard library."""

import argparse
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import fcntl
from fnmatch import fnmatchcase
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import stat
import sys
import tarfile
import tempfile
import zlib


FORMAT = "doers-local-backup-v1"
MANIFEST = "manifest.json"
STAMP_FORMAT = "%Y%m%dT%H%M%S.%fZ"
STAMP_PATTERN = re.compile(r"[0-9]{8}T[0-9]{6}\.[0-9]{6}Z")
NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")
EXTENSIONS = {"sqlite": ".sqlite", "directory": ".tar.gz"}
DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
CHUNK_SIZE = 1024 * 1024
SQLITE_HEADER = b"SQLite format 3\x00"
SQLITE_SIDECARS = ("-wal", "-shm", "-journal")


class BackupError(Exception):
    pass


@dataclass(frozen=True)
class Source:
    name: str
    kind: str
    path: Path
    exclude: tuple
    sqlite_auto: bool = False


@dataclass(frozen=True)
class Artifact:
    name: str
    kind: str
    file: str
    size: int
    sha256: str


@contextmanager
def open_directory(path, *, dir_fd=None):
    fd = os.open(path, DIRECTORY_FLAGS, dir_fd=dir_fd)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def open_source_directory(path):
    """Open each path component relative to the preceding directory descriptor."""
    fd = os.open(path.anchor, DIRECTORY_FLAGS)
    try:
        for component in path.parts[1:]:
            child = os.open(component, DIRECTORY_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


@contextmanager
def open_regular(path, *, dir_fd=None):
    fd = os.open(path, READ_FLAGS, dir_fd=dir_fd)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise BackupError("esperado um arquivo regular")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            yield stream
    finally:
        os.close(fd)


def create_private_file(path):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    return os.fdopen(fd, "wb")


def valid_name_and_kind(name, kind):
    return (
        isinstance(name, str) and NAME_PATTERN.fullmatch(name)
        and isinstance(kind, str) and kind in EXTENSIONS
    )


def read_sources(path):
    with open_regular(path) as stream:
        entries = json.load(stream)
    if not isinstance(entries, list) or not entries:
        raise BackupError("o manifesto de origens deve conter uma lista não vazia")

    sources = []
    names = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise BackupError("item inválido no manifesto de origens")
        name, kind, raw_path = (entry.get(key) for key in ("name", "kind", "path"))
        if not valid_name_and_kind(name, kind) or name.casefold() in names:
            raise BackupError("nome ou tipo inválido ou duplicado no manifesto de origens")
        if not isinstance(raw_path, str) or "\0" in raw_path:
            raise BackupError("caminho inválido no manifesto de origens")
        source_path = Path(raw_path)
        if not source_path.is_absolute() or ".." in source_path.parts:
            raise BackupError("as origens exigem caminhos absolutos sem '..'")
        exclude = entry.get("exclude", [])
        if (not isinstance(exclude, list)
                or any(not isinstance(pattern, str) or not pattern for pattern in exclude)
                or (kind == "sqlite" and "exclude" in entry)):
            raise BackupError("exclusões inválidas no manifesto de origens")
        sqlite_mode = entry.get("sqlite")
        if sqlite_mode not in (None, "auto") or (kind == "sqlite" and sqlite_mode is not None):
            raise BackupError("opção sqlite inválida no manifesto de origens")
        if set(entry) - {"name", "kind", "path", "exclude", "sqlite"}:
            raise BackupError("campo desconhecido no manifesto de origens")
        names.add(name.casefold())
        sources.append(Source(name, kind, source_path, tuple(exclude), sqlite_mode == "auto"))
    return sources


def restore_sidecar_owner(source, info, existed):
    """Sidecars SQLite created while reading belong to the database owner, never to root."""
    for suffix in SQLITE_SIDECARS:
        sidecar = source.with_name(source.name + suffix)
        if suffix in existed:
            continue
        try:
            created = sidecar.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(created.st_mode):
            continue
        if (created.st_uid, created.st_gid) != (info.st_uid, info.st_gid):
            os.chown(sidecar, info.st_uid, info.st_gid, follow_symlinks=False)
        os.chmod(sidecar, stat.S_IMODE(info.st_mode), follow_symlinks=False)


def backup_sqlite(source, output):
    info = source.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise BackupError("a origem SQLite deve ser um arquivo regular")
    existed = {suffix for suffix in SQLITE_SIDECARS
               if os.path.lexists(source.with_name(source.name + suffix))}
    output.touch(mode=0o600, exist_ok=False)
    source_uri = f"{source.as_uri()}?mode=ro"
    try:
        with closing(sqlite3.connect(source_uri, uri=True)) as original:
            with closing(sqlite3.connect(output)) as snapshot:
                original.backup(snapshot, pages=256)
                if snapshot.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                    raise BackupError("falha ao consolidar o SQLite em um único arquivo")
    finally:
        restore_sidecar_owner(source, info, existed)
    # SQLite builds may retain WAL sidecars after switching back to DELETE.
    for suffix in ("-wal", "-shm"):
        output.with_name(output.name + suffix).unlink(missing_ok=True)


def excluded(relative, name, exclude):
    return any(fnmatchcase(str(relative) if "/" in pattern else name, pattern)
               for pattern in exclude)


def is_sqlite(stream):
    header = stream.read(len(SQLITE_HEADER))
    stream.seek(0)
    return header == SQLITE_HEADER


def sqlite_sidecar(name, names):
    return any(name.endswith(suffix) and name[:-len(suffix)] in names for suffix in SQLITE_SIDECARS)


def add_directory(archive, fd, parent, exclude, sqlite_root=None, stage=None):
    """Add a tree to the archive. With sqlite_root, SQLite files are copied online."""
    entries = sorted(os.listdir(fd))
    present = set(entries)
    for name in entries:
        relative = parent / name
        if excluded(relative, name, exclude):
            continue
        if sqlite_root is not None and sqlite_sidecar(name, present):
            continue

        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        if stat.S_ISLNK(info.st_mode):
            continue
        member = tarfile.TarInfo(str(relative))
        member.mode = stat.S_IMODE(info.st_mode) & 0o777
        member.mtime = int(info.st_mtime)

        if stat.S_ISDIR(info.st_mode):
            with open_directory(name, dir_fd=fd) as child_fd:
                if not os.path.samestat(info, os.fstat(child_fd)):
                    raise BackupError("um diretório de origem mudou durante o backup")
                member.type = tarfile.DIRTYPE
                archive.addfile(member)
                add_directory(archive, child_fd, relative, exclude, sqlite_root, stage)
        elif stat.S_ISREG(info.st_mode):
            with open_regular(name, dir_fd=fd) as stream:
                opened = os.fstat(stream.fileno())
                if not os.path.samestat(info, opened):
                    raise BackupError("um arquivo de origem mudou durante o backup")
                if sqlite_root is not None and is_sqlite(stream):
                    # A consistent online copy replaces the live file and its sidecars.
                    snapshot = Path(stage) / f"sqlite-{len(os.listdir(stage))}.sqlite"
                    try:
                        backup_sqlite(sqlite_root.joinpath(*relative.parts), snapshot)
                    except sqlite3.Error:
                        raise BackupError(f"falha na cópia online de {relative}") from None
                    with open_regular(snapshot) as copy:
                        member.size = os.fstat(copy.fileno()).st_size
                        archive.addfile(member, copy)
                    snapshot.unlink()
                    continue
                member.size = opened.st_size
                archive.addfile(member, stream)
        else:
            raise BackupError("a origem contém um arquivo especial sem exclusão")


def backup_directory(source, output, exclude, sqlite_auto=False):
    with open_source_directory(source) as fd, create_private_file(output) as stream:
        with tarfile.open(fileobj=stream, mode="w:gz") as archive:
            if not sqlite_auto:
                add_directory(archive, fd, PurePosixPath(), exclude)
                return
            with tempfile.TemporaryDirectory(prefix=".sqlite-", dir=output.parent) as stage:
                add_directory(archive, fd, PurePosixPath(), exclude, source, stage)


def fingerprint(stream, copy=None):
    digest = hashlib.sha256()
    size = 0
    for block in iter(lambda: stream.read(CHUNK_SIZE), b""):
        size += len(block)
        digest.update(block)
        if copy is not None:
            copy.write(block)
    return size, digest.hexdigest()


def read_backup(fd):
    with open_regular(MANIFEST, dir_fd=fd) as stream:
        manifest = json.load(stream)
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise BackupError("formato de manifesto de backup inválido")
    stamp = manifest.get("created_at")
    entries = manifest.get("items")
    if (not isinstance(stamp, str) or not STAMP_PATTERN.fullmatch(stamp)
            or not isinstance(entries, list) or not entries):
        raise BackupError("manifesto de backup inválido")
    datetime.strptime(stamp, STAMP_FORMAT)

    artifacts = []
    names = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise BackupError("item inválido no manifesto de backup")
        name, kind, filename, size, digest = (
            entry.get(key) for key in ("name", "kind", "file", "size", "sha256")
        )
        if (not valid_name_and_kind(name, kind) or name.casefold() in names
                or filename != name + EXTENSIONS[kind] or type(size) is not int or size < 0
                or not isinstance(digest, str) or not SHA256_PATTERN.fullmatch(digest)):
            raise BackupError("metadados inválidos no manifesto de backup")
        names.add(name.casefold())
        artifacts.append(Artifact(name, kind, filename, size, digest))
    if set(os.listdir(fd)) != {MANIFEST, *(item.file for item in artifacts)}:
        raise BackupError("os arquivos da pasta divergem do manifesto de backup")
    return stamp, artifacts


def prune_backups(destination, fd, keep):
    owned = []
    for name in os.listdir(fd):
        if not STAMP_PATTERN.fullmatch(name):
            continue
        try:
            with open_directory(name, dir_fd=fd) as backup_fd:
                stamp, artifacts = read_backup(backup_fd)
                regular_files = all(stat.S_ISREG(os.stat(
                    item.file, dir_fd=backup_fd, follow_symlinks=False
                ).st_mode) for item in artifacts)
                if stamp == name and regular_files:
                    owned.append(name)
        except (BackupError, OSError, ValueError):
            continue
    for name in sorted(owned, reverse=True)[keep:]:
        shutil.rmtree(destination / name)
    os.fsync(fd)


def create_backup(manifest_path, destination, keep):
    sources = read_sources(manifest_path)
    resolved_destination = destination.resolve()
    for source in sources:
        resolved_source = source.path.resolve(strict=True)
        if (resolved_source.is_relative_to(resolved_destination)
                or (source.kind == "directory"
                    and resolved_destination.is_relative_to(resolved_source))):
            raise BackupError("o destino deve ficar fora das origens e vice-versa")

    destination.mkdir(mode=0o700, exist_ok=True)
    with open_directory(destination) as fd:
        info = os.fstat(fd)
        if stat.S_IMODE(info.st_mode) != 0o700 or info.st_uid != os.geteuid():
            raise BackupError("o destino deve pertencer ao usuário atual e ter modo 0700")
        fcntl.flock(fd, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(prefix=".backup-", dir=destination) as stage:
            staged = Path(stage)
            artifacts = []
            for source in sources:
                output = staged / (source.name + EXTENSIONS[source.kind])
                try:
                    if source.kind == "sqlite":
                        backup_sqlite(source.path, output)
                    else:
                        backup_directory(source.path, output, source.exclude, source.sqlite_auto)
                    with open_regular(output) as stream:
                        size, digest = fingerprint(stream)
                        os.fsync(stream.fileno())
                except (BackupError, OSError, sqlite3.Error, tarfile.TarError) as error:
                    detail = str(error) if isinstance(error, BackupError) else "falha na cópia"
                    raise BackupError(f"{source.name} — {detail}") from None
                artifacts.append(Artifact(source.name, source.kind, output.name, size, digest))

            stamp = datetime.now(timezone.utc).strftime(STAMP_FORMAT)
            manifest = {"format": FORMAT, "created_at": stamp,
                        "items": [asdict(item) for item in artifacts]}
            with create_private_file(staged / MANIFEST) as stream:
                stream.write((json.dumps(manifest, indent=2) + "\n").encode())
                stream.flush()
                os.fsync(stream.fileno())
            with open_directory(staged) as stage_fd:
                os.fsync(stage_fd)
            published = destination / stamp
            if os.path.lexists(published):
                raise BackupError("já existe uma pasta para o horário deste backup")
            staged.rename(published)
            os.fsync(fd)
        print(stamp)
        for item in artifacts:
            print(f"{item.file} {item.size} {item.sha256}")
        prune_backups(destination, fd, keep)


def restore_tar(path, destination):
    destination.mkdir(mode=0o700)
    with gzip.open(path, "rb") as compressed:
        with tarfile.open(fileobj=compressed, mode="r:") as archive:
            for member in archive:
                relative = PurePosixPath(member.name)
                if (not relative.parts or relative.is_absolute() or ".." in relative.parts
                        or not (member.isdir() or member.isfile())):
                    raise BackupError("entrada insegura no tar")
                target = destination.joinpath(*relative.parts)
                if member.isdir():
                    target.mkdir(mode=0o700)
                else:
                    with archive.extractfile(member) as source, create_private_file(target) as output:
                        shutil.copyfileobj(source, output)
                print(f"{json.dumps(member.name)} {member.size}")
            # tarfile can stop silently on a malformed header after a valid member.
            compressed.seek(archive.offset)
            end_marker = bytes(2 * tarfile.BLOCKSIZE)
            if compressed.read(len(end_marker)) != end_marker:
                raise BackupError("marcador de fim do tar inválido")
        # Read padding and validate the gzip trailer as well.
        for padding in iter(lambda: compressed.read(CHUNK_SIZE), b""):
            if padding.strip(b"\0"):
                raise BackupError("dados inesperados após o fim do tar")


def check_restored_sqlite(tree):
    for path in sorted(tree.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        with path.open("rb") as stream:
            if stream.read(len(SQLITE_HEADER)) != SQLITE_HEADER:
                continue
        uri = f"{path.as_uri()}?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise BackupError(f"PRAGMA integrity_check falhou em {path.relative_to(tree)}")
        print(f"sqlite ok {json.dumps(str(path.relative_to(tree)))}")


def plan_directory(fd, parent, exclude, sqlite_auto, totals):
    entries = sorted(os.listdir(fd))
    present = set(entries)
    for name in entries:
        relative = parent / name
        if excluded(relative, name, exclude) or (sqlite_auto and sqlite_sidecar(name, present)):
            continue
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        if stat.S_ISLNK(info.st_mode):
            totals["symlinks"] += 1
        elif stat.S_ISDIR(info.st_mode):
            with open_directory(name, dir_fd=fd) as child_fd:
                plan_directory(child_fd, relative, exclude, sqlite_auto, totals)
        elif stat.S_ISREG(info.st_mode):
            totals["files"] += 1
            totals["bytes"] += info.st_size
            if sqlite_auto:
                with open_regular(name, dir_fd=fd) as stream:
                    if is_sqlite(stream):
                        totals["sqlite"].append(str(relative))
        else:
            totals["special"].append(str(relative))


def plan_backup(manifest_path):
    """Report what a backup would read, without writing anything."""
    report = []
    for source in read_sources(manifest_path):
        totals = {"name": source.name, "kind": source.kind, "path": str(source.path),
                  "files": 0, "bytes": 0, "symlinks": 0, "sqlite": [], "special": []}
        if source.kind == "sqlite":
            totals["files"], totals["bytes"] = 1, source.path.stat().st_size
        else:
            with open_source_directory(source.path) as fd:
                plan_directory(fd, PurePosixPath(), source.exclude, source.sqlite_auto, totals)
        report.append(totals)
    print(json.dumps({"sources": report, "bytes": sum(item["bytes"] for item in report)}, indent=2))
    if any(item["special"] for item in report):
        raise BackupError("há arquivos especiais sem exclusão; veja \"special\" no relatório")


def publish_status(destination, status_dir, keep=3):
    """Copy only the newest manifests to a tree the monitor account may read."""
    names = sorted((name for name in os.listdir(destination) if STAMP_PATTERN.fullmatch(name)), reverse=True)
    published = []
    for name in names:
        try:
            with open_directory(destination / name) as fd:
                stamp, _ = read_backup(fd)
                with open_regular(MANIFEST, dir_fd=fd) as stream:
                    payload = stream.read()
        except (BackupError, OSError, ValueError):
            continue
        if stamp != name:
            continue
        published.append((name, payload))
        if len(published) == keep:
            break
    status_dir.mkdir(mode=0o755, exist_ok=True)
    os.chmod(status_dir, 0o755)
    wanted = {name for name, _ in published}
    for name, payload in published:
        folder = status_dir / name
        folder.mkdir(mode=0o755, exist_ok=True)
        os.chmod(folder, 0o755)
        temp = folder / f".{MANIFEST}.tmp"
        temp.unlink(missing_ok=True)
        with create_private_file(temp) as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp, 0o644)
        temp.replace(folder / MANIFEST)
    for entry in os.listdir(status_dir):
        if STAMP_PATTERN.fullmatch(entry) and entry not in wanted:
            shutil.rmtree(status_dir / entry)
    print(f"status publicado {len(published)}")


def latest_backup(destination):
    names = sorted((name for name in os.listdir(destination) if STAMP_PATTERN.fullmatch(name)), reverse=True)
    if not names:
        raise BackupError("nenhum backup encontrado no destino")
    print(f"verificando {names[0]}")
    return destination / names[0]


def verify_backup(folder):
    with open_directory(folder) as fd, tempfile.TemporaryDirectory(prefix="doers-restore-") as temp:
        _, artifacts = read_backup(fd)
        restore_root = Path(temp)
        for item in artifacts:
            restored = restore_root / item.file
            try:
                with open_regular(item.file, dir_fd=fd) as source, create_private_file(restored) as output:
                    size, digest = fingerprint(source, output)
                if size != item.size or digest != item.sha256:
                    raise BackupError("tamanho ou SHA-256 divergente")
                print(f"{item.file} {size} {digest}")
                if item.kind == "sqlite":
                    uri = f"{restored.as_uri()}?mode=ro&immutable=1"
                    with closing(sqlite3.connect(uri, uri=True)) as db:
                        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                            raise BackupError("PRAGMA integrity_check falhou")
                else:
                    tree = restore_root / f"{item.file}.restored"
                    restore_tar(restored, tree)
                    check_restored_sqlite(tree)
            except (BackupError, EOFError, OSError, sqlite3.Error, tarfile.TarError, zlib.error) as error:
                detail = str(error) if isinstance(error, BackupError) else "falha na restauração"
                raise BackupError(f"{item.file} — {detail}") from None


def main():
    parser = argparse.ArgumentParser(description="Backup local e verificação de restauração Doers")
    parser.add_argument("--manifest", type=Path, help="manifesto JSON de origens")
    parser.add_argument("--destination", type=Path, help="pasta privada que recebe os backups")
    parser.add_argument("--keep", type=int, help="quantidade de backups a manter (padrão 14)")
    parser.add_argument("--verify", type=Path, help="pasta do backup a restaurar e verificar")
    parser.add_argument("--plan", action="store_true", help="lista o que o manifesto leria, sem gravar")
    parser.add_argument("--verify-latest", type=Path, help="verifica o backup mais novo desta pasta de destino")
    parser.add_argument("--publish-status", nargs=2, type=Path, metavar=("DESTINO", "STATUS"),
                        help="copia só os manifestos recentes para uma pasta legível pelo monitor")
    args = parser.parse_args()

    if args.publish_status is not None:
        if any(value is not None for value in (args.manifest, args.destination, args.keep, args.verify,
                                                args.verify_latest)) or args.plan:
            parser.error("--publish-status deve ser usado sozinho")
    elif args.verify_latest is not None:
        if any(value is not None for value in (args.manifest, args.destination, args.keep, args.verify)) or args.plan:
            parser.error("--verify-latest deve ser usado sozinho")
    elif args.plan:
        if args.manifest is None or args.destination is not None or args.verify is not None:
            parser.error("--plan exige só --manifest")
    elif args.verify is not None:
        if args.manifest is not None or args.destination is not None or args.keep is not None:
            parser.error("--verify deve ser usado sozinho")
    elif args.manifest is None or args.destination is None:
        parser.error("informe --manifest e --destination ou use --verify")
    if args.keep is not None and args.keep < 1:
        parser.error("--keep exige um inteiro positivo")

    os.umask(0o077)
    try:
        if args.publish_status is not None:
            publish_status(*args.publish_status)
        elif args.verify_latest is not None:
            verify_backup(latest_backup(args.verify_latest))
        elif args.plan:
            plan_backup(args.manifest)
        elif args.verify is not None:
            verify_backup(args.verify)
        else:
            create_backup(args.manifest, args.destination, args.keep or 14)
    except BackupError as error:
        print(f"Erro — {error}", file=sys.stderr)
        return 1
    except (EOFError, OSError, ValueError, sqlite3.Error, tarfile.TarError):
        print("Erro — manifesto inválido ou falha de acesso ao backup", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
