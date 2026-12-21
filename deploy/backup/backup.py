#!/usr/bin/env python3
"""Create and verify local Doers backups on Unix with Python's standard library."""

import argparse
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, field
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
import unicodedata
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
    exclude_links: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Artifact:
    name: str
    kind: str
    file: str
    size: int
    sha256: str
    exclusions: dict = field(default_factory=dict)
    links_sha256: str | None = None


def safe_path(name):
    if not isinstance(name, str) or not name or '\0' in name:
        return False
    path = PurePosixPath(name)
    return bool(path.parts) and not path.is_absolute() and '..' not in path.parts and str(path) == name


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
    if not path.is_absolute() or '..' in path.parts:
        raise BackupError('diretório inválido')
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
def open_regular(path, *, dir_fd=None, nlink=1):
    fd = os.open(path, READ_FLAGS, dir_fd=dir_fd)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != nlink:
            raise BackupError("esperado um arquivo regular sem hard links")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            yield stream
    finally:
        os.close(fd)


def create_private_file(path, *, dir_fd=None):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=dir_fd)
    return os.fdopen(fd, "wb")


def valid_name_and_kind(name, kind):
    return (
        isinstance(name, str) and NAME_PATTERN.fullmatch(name)
        and isinstance(kind, str) and kind in EXTENSIONS
    )


def read_sources(path):
    with open_source_directory(path.absolute().parent) as parent, open_regular(path.name, dir_fd=parent) as stream:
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
        links = entry.get("exclude_links", {})
        if (not isinstance(links, dict) or (kind == "sqlite" and "exclude_links" in entry)
                or any(not safe_path(key) or not isinstance(value, str) or not SHA256_PATTERN.fullmatch(value)
                       for key, value in links.items())):
            raise BackupError("classificação de links inválida")
        if set(entry) - {"name", "kind", "path", "exclude", "sqlite", "exclude_links"}:
            raise BackupError("campo desconhecido no manifesto de origens")
        names.add(name.casefold())
        sources.append(Source(name, kind, source_path, tuple(exclude), sqlite_mode == "auto", links))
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


def sqlite_files(source, expected=None):
    with open_source_directory(source.parent) as fd:
        info = os.stat(source.name, dir_fd=fd, follow_symlinks=False)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or (expected is not None and not os.path.samestat(info, expected))):
            raise BackupError("origem SQLite insegura ou alterada")
        existed = set()
        for suffix in SQLITE_SIDECARS:
            try:
                aux = os.stat(source.name + suffix, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(aux.st_mode) or aux.st_nlink != 1:
                raise BackupError("auxiliar SQLite inseguro")
            existed.add(suffix)
        return info, existed


def backup_sqlite(source, output, expected=None):
    info, existed = sqlite_files(source, expected)
    output.touch(mode=0o600, exist_ok=False)
    source_uri = f"{source.as_uri()}?mode=ro"
    try:
        with closing(sqlite3.connect(source_uri, uri=True)) as original:
            with closing(sqlite3.connect(output)) as snapshot:
                original.backup(snapshot, pages=256)
                if snapshot.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                    raise BackupError("falha ao consolidar o SQLite em um único arquivo")
    finally:
        sqlite_files(source, info)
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


def collision_key(name):
    return unicodedata.normalize('NFC', unicodedata.normalize('NFD', name).casefold())


def profile(parts):
    if parts and collision_key(parts[0]) == 'profiles':
        if len(parts) < 2:
            raise BackupError('entrada insegura em profiles')
        return parts[:2]
    return ()


def confined(name, target, root=None, directories=()):
    """Never resolve on disk. Only cancel components proven to be directories."""
    path = PurePosixPath(name)
    scope = profile(path.parts)
    base = path.parent.parts
    parts = PurePosixPath(target).parts
    if not target or '\0' in target or len(base) < len(scope):
        raise BackupError('alvo inválido')
    current = base
    if target.startswith('/'):
        if root is None or parts[:len(root.parts)] != root.parts:
            raise BackupError('link absoluto externo')
        parts = parts[len(root.parts):]
        if parts[:len(scope)] != scope:
            raise BackupError('link entre perfis')
        parts = parts[len(scope):]
        current = scope
    for part in parts:
        if part == '..':
            if len(current) <= len(scope) or (current != base[:len(current)] and '/'.join(current) not in directories):
                raise BackupError('link sai da origem ou perfil')
            current = current[:-1]
        else:
            current += (part,)
            if profile(current) != scope:
                raise BackupError('link entre perfis')
    relative = os.path.relpath('/' + '/'.join(current), '/' + '/'.join(base))
    # PurePosixPath and relpath drop trailing directory requirements. Keep
    # the original spelling for relative links that need no cancellation.
    if not target.startswith('/') and PurePosixPath(relative).parts == parts:
        return target
    components = target.split('/')
    end = len(components)
    while end and components[end - 1] in ('', '.'):
        end -= 1
    return '/'.join([relative, *components[end:]])


def link_hash(value):
    return hashlib.sha256(os.fsencode(value)).hexdigest()


def unsafe_chains(targets):
    """Expand known links in memory only: alias -> . must not hide profiles/b."""
    aliases = {}
    ambiguous = set()
    for name, target in targets.items():
        key = collision_key(name)
        if key in aliases:
            ambiguous.add(key)
        else:
            aliases[key] = target
    for name, target in targets.items():
        if collision_key(name) in ambiguous:
            yield name
            continue
        path = PurePosixPath(name)
        scope = profile(path.parts)
        current = path.parent.parts
        pending = list(reversed(PurePosixPath(target).parts))
        hops = 0
        while pending:
            part = pending.pop()
            if part == '..':
                if len(current) <= len(scope):
                    yield name
                    break
                current = current[:-1]
                continue
            if not current and collision_key(part) == 'profiles':
                yield name
                break
            candidate = current + (part,)
            key = collision_key('/'.join(candidate))
            if key in ambiguous:
                yield name
                break
            alias = aliases.get(key)
            if alias is None:
                current = candidate
            else:
                hops += 1
                if hops > 40:
                    yield name
                    break
                pending.extend(reversed(PurePosixPath(alias).parts))


class LinkPlan:
    def __init__(self, source, report=None):
        self.hard = {}
        self.symbolic = {}
        self.targets = {}
        self.blocked = set()
        groups = {}
        directories = set()

        def walk(fd, parent):
            for name in os.listdir(fd):
                path = parent / name
                key = str(path)
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode):
                    self.symbolic[key] = os.readlink(name, dir_fd=fd)
                elif stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
                    groups.setdefault((info.st_dev, info.st_ino), []).append(key)
                    self.hard[key] = info
                elif stat.S_ISDIR(info.st_mode) and not excluded(path, name, source.exclude):
                    directories.add(key)
                    with open_directory(name, dir_fd=fd) as child:
                        walk(child, path)
                elif report is None and not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode) or stat.S_ISSOCK(info.st_mode)):
                    raise BackupError('arquivo especial; revise --plan')

        with open_source_directory(source.path) as fd:
            walk(fd, PurePosixPath())
        for names in groups.values():
            if (any(self.hard[key].st_nlink != len(names) for key in names)
                    or len({profile(PurePosixPath(key).parts) for key in names}) != 1
                    or any(excluded(key, PurePosixPath(key).name, source.exclude) for key in names)):
                if report is None:
                    raise BackupError(f'{source.name}: hard link fora da origem, excluído ou entre perfis; revise st_nlink')
                self.blocked.update(names)
        for key, target in self.symbolic.items():
            digest = link_hash(target)
            if source.exclude_links.get(key) == digest:
                continue
            try:
                if key in source.exclude_links:
                    raise BackupError('alvo alterado')
                self.targets[key] = confined(key, target, source.path, directories)
            except BackupError:
                if report is None:
                    raise BackupError(f'{source.name}: link não classificado; revise --plan') from None
                report['unclassified_links'][key] = digest
        for key in list(unsafe_chains(self.targets)):
            if report is None:
                raise BackupError(f'{source.name}: cadeia de links insegura; revise --plan')
            report['unclassified_links'][key] = link_hash(self.symbolic[key])
            del self.targets[key]
        if report is not None:
            report.update(hardlink_groups=len(groups), hardlink_names=len(self.hard),
                          blocked_hardlink_names=len(self.blocked), internal_links=len(self.targets),
                          symlinks=len(self.symbolic))


def directory_entries(source, fd, parent, exclusions, links, plan=None):
    """Plan and creation share type checks before globs. Bases sort before sidecars."""
    databases = set()
    names = set(os.listdir(fd))
    for name in sorted(names):
        relative = parent / name
        key = str(relative)
        if key in links.blocked:
            continue
        if sqlite_sidecar(name, databases):
            exclusions[key] = 'sqlite-sidecar'
            continue
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        mode = info.st_mode
        if stat.S_ISLNK(mode):
            target = os.readlink(name, dir_fd=fd)
            if links.symbolic.pop(key, None) != target:
                raise BackupError('link alterado durante a cópia')
            if key in links.targets:
                yield relative, info, None, False
            elif key in source.exclude_links:
                exclusions[key] = 'symlink:' + link_hash(target)
        elif stat.S_ISSOCK(mode):
            exclusions[key] = 'socket'
        elif not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
            if plan is None:
                raise BackupError('arquivo especial ou hard link; revise --plan')
            plan['special'].append(key)
        elif excluded(relative, name, source.exclude):
            exclusions[key] = 'pattern'
            # A glob on a database must not leak committed rows via its WAL.
            # Only inspect excluded files with potential companions, never by suffix alone.
            if (source.sqlite_auto and stat.S_ISREG(mode)
                    and any(name + suffix in names for suffix in SQLITE_SIDECARS)):
                with open_regular(name, dir_fd=fd) as stream:
                    if not os.path.samestat(info, os.fstat(stream.fileno())):
                        raise BackupError('um arquivo de origem mudou durante o backup')
                    if is_sqlite(stream):
                        sqlite_files(source.path / relative, info)
                        databases.add(name)
        elif stat.S_ISDIR(mode):
            with open_directory(name, dir_fd=fd) as child_fd:
                if not os.path.samestat(info, os.fstat(child_fd)):
                    raise BackupError('um diretório de origem mudou durante o backup')
                yield relative, info, None, False
                yield from directory_entries(source, child_fd, relative, exclusions, links, plan)
        else:
            expected = links.hard.pop(key, None)
            if expected is not None and (not os.path.samestat(info, expected) or info.st_ctime_ns != expected.st_ctime_ns):
                raise BackupError('hard link alterado durante a cópia')
            with open_regular(name, dir_fd=fd, nlink=expected.st_nlink if expected else 1) as stream:
                opened = os.fstat(stream.fileno())
                if not os.path.samestat(info, opened):
                    raise BackupError('um arquivo de origem mudou durante o backup')
                database = source.sqlite_auto and is_sqlite(stream)
                if database:
                    databases.add(name)
                    if plan is not None:
                        sqlite_files(source.path / relative, opened)
                yield relative, opened, stream, database
                if expected and os.fstat(stream.fileno()).st_ctime_ns != expected.st_ctime_ns:
                    raise BackupError('hard link alterado durante a cópia')


class LinkInventory:
    """PAX carries each record; the private manifest binds their ordered set."""
    def __init__(self):
        self.files = {}
        self.symbolic = {}
        self.digest = hashlib.sha256()
        self.count = 0

    def record(self, member, writing=False):
        name, target = member.name, member.linkname
        if member.size or not safe_path(name):
            raise BackupError('entrada insegura no tar')
        if member.issym():
            if confined(name, target) != target:
                raise BackupError('entrada insegura no tar')
            self.symbolic[name] = target
            proof = link_hash(target)
        else:
            if (target not in self.files or profile(PurePosixPath(target).parts) != profile(PurePosixPath(name).parts)):
                raise BackupError('entrada insegura de hard link')
            size, digest = self.files[target]
            proof = f'{size}:{digest}'
        if writing:
            member.pax_headers['DOERS.link'] = proof
        elif member.pax_headers.get('DOERS.link') != proof:
            raise BackupError('entrada insegura: SHA-256 ou tamanho de link divergente')
        self.digest.update(json.dumps([name, target, proof]).encode())
        self.count += 1

    def checksum(self):
        if next(unsafe_chains(self.symbolic), None) is not None:
            raise BackupError('cadeia de links insegura')
        return self.digest.hexdigest() if self.count else None


class HashingReader:
    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()

    def read(self, n):
        data = self.stream.read(n)
        self.digest.update(data)
        return data


def add_directory(archive, fd, source, exclusions, stage, links):
    inventory = LinkInventory()
    first = {}
    for relative, info, stream, database in directory_entries(source, fd, PurePosixPath(), exclusions, links):
        member = tarfile.TarInfo(str(relative))
        member.mode = stat.S_IMODE(info.st_mode) & 0o777
        member.mtime = int(info.st_mtime)

        if stat.S_ISLNK(info.st_mode):
            member.type = tarfile.SYMTYPE
            member.linkname = links.targets[member.name]
            inventory.record(member, writing=True)
            archive.addfile(member)
        elif stream is None:
            member.type = tarfile.DIRTYPE
            archive.addfile(member)
        elif database and stage is None:
            # Header-only estimate: no snapshot, WAL consolidation may change the size.
            sqlite_files(source.path / relative, info)
            member.size = info.st_size
            archive.addfile(member)
        elif database:
            snapshot = Path(stage) / 'snapshot.sqlite'
            backup_sqlite(source.path / relative, snapshot, info)
            with open_regular(snapshot) as copy:
                member.size = os.fstat(copy.fileno()).st_size
                archive.addfile(member, copy)
            snapshot.unlink()
        elif info.st_nlink > 1:
            inode = info.st_dev, info.st_ino
            if inode in first:
                member.type = tarfile.LNKTYPE
                member.linkname = first[inode]
                inventory.record(member, writing=True)
                archive.addfile(member)
            else:
                first[inode] = member.name
                member.size = info.st_size
                reader = HashingReader(stream)
                archive.addfile(member, reader)
                inventory.files[member.name] = member.size, reader.digest.hexdigest()
        else:
            member.size = info.st_size
            archive.addfile(member, stream)
    if links.hard or links.symbolic:
        raise BackupError('links ausentes ou alterados durante a cópia')
    return inventory.checksum()


def backup_directory(source, output, exclusions, links):
    with open_source_directory(source.path) as fd, create_private_file(output) as stream:
        with tarfile.open(fileobj=stream, mode="w:gz") as archive:
            with tempfile.TemporaryDirectory(prefix=".sqlite-", dir=output.parent) as stage:
                return add_directory(archive, fd, source, exclusions, stage, links)


def fingerprint(stream, copy=None):
    digest = hashlib.sha256()
    size = 0
    for block in iter(lambda: stream.read(CHUNK_SIZE), b""):
        size += len(block)
        digest.update(block)
        if copy is not None:
            copy.write(block)
    return size, digest.hexdigest()


def exclusion_digest(filename, exclusions):
    return hashlib.sha256(json.dumps([filename, exclusions], sort_keys=True).encode()).hexdigest()


def read_backup(fd):
    with open_regular(MANIFEST, dir_fd=fd) as stream:
        manifest = json.load(stream)
    stamp, artifacts = parse_manifest(manifest)
    if set(os.listdir(fd)) != {MANIFEST, *(item.file for item in artifacts)}:
        raise BackupError("os arquivos da pasta divergem do manifesto de backup")
    return stamp, artifacts


def parse_manifest(manifest):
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
        exclusions = entry.get('exclusions', {})
        if 'exclusions' in entry or 'exclusions_sha256' in entry or 'exclusion_policy' in manifest:
            if (manifest.get('exclusion_policy') != 'explicit-v1' or 'exclusions' not in entry
                    or not isinstance(exclusions, dict) or (kind == 'sqlite' and exclusions)
                    or entry.get('exclusions_sha256') != exclusion_digest(filename, exclusions)):
                raise BackupError('inventário de exclusões inválido')
            for key, reason in exclusions.items():
                if (not safe_path(key) or not isinstance(reason, str)
                        or not re.fullmatch(r'socket|pattern|sqlite-sidecar|symlink:[0-9a-f]{64}', reason)):
                    raise BackupError('exclusão inválida')
        links = entry.get('links_sha256')
        if links is not None and (kind != 'directory' or not isinstance(links, str) or not SHA256_PATTERN.fullmatch(links)):
            raise BackupError('inventário de links inválido')
        artifacts.append(Artifact(name, kind, filename, size, digest, exclusions, links))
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
    destination = destination.absolute()
    for source in sources:
        if (source.path.is_relative_to(destination)
                or (source.kind == "directory"
                    and destination.is_relative_to(source.path))):
            raise BackupError("o destino deve ficar fora das origens e vice-versa")

    plans = {s.name: LinkPlan(s) for s in sources if s.kind == 'directory'}
    with open_source_directory(destination.parent) as parent:
        try:
            os.mkdir(destination.name, mode=0o700, dir_fd=parent)
        except FileExistsError:
            pass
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
                exclusions = {}
                links = None
                try:
                    if source.kind == "sqlite":
                        backup_sqlite(source.path, output)
                    else:
                        links = backup_directory(source, output, exclusions, plans[source.name])
                    with open_regular(output) as stream:
                        size, digest = fingerprint(stream)
                        os.fsync(stream.fileno())
                except (BackupError, OSError, sqlite3.Error, tarfile.TarError) as error:
                    detail = str(error) if isinstance(error, BackupError) else "falha na cópia"
                    raise BackupError(f"{source.name} — {detail}") from None
                artifacts.append(Artifact(source.name, source.kind, output.name, size, digest, exclusions, links))

            stamp = datetime.now(timezone.utc).strftime(STAMP_FORMAT)
            manifest = {"format": FORMAT, "created_at": stamp, "exclusion_policy": "explicit-v1",
                        "items": [dict(asdict(item), exclusions_sha256=exclusion_digest(item.file, item.exclusions))
                                  for item in artifacts]}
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


def restore_tar(path, destination, exclusions=(), links_sha256=None):
    destination = destination.absolute()
    with open_source_directory(destination.parent):
        if os.path.lexists(destination):
            raise BackupError('destino de restauração ocupado')
        with tempfile.TemporaryDirectory(dir=destination.parent) as stage:
            tree = Path(stage) / 'tree'
            tree.mkdir(mode=0o700)
            restore_tree(path, tree, exclusions, links_sha256)
            tree.rename(destination)


def restore_tree(path, destination, exclusions, links_sha256):
    inventory = LinkInventory()
    seen = set()
    directories = {PurePosixPath()}
    with open_source_directory(path.absolute().parent) as parent, open_regular(path.name, dir_fd=parent) as raw, \
            gzip.GzipFile(fileobj=raw, mode='rb') as compressed:
        with tarfile.open(fileobj=compressed, mode="r:") as archive:
            for member in archive:
                relative = PurePosixPath(member.name)
                link = member.issym() or member.islnk()
                if (not safe_path(member.name) or relative.parent not in directories or member.name in seen
                        or member.name in exclusions or member.sparse is not None
                        or (not link and (member.linkname or member.type not in (tarfile.DIRTYPE, tarfile.REGTYPE, tarfile.AREGTYPE)))):
                    raise BackupError("entrada insegura no tar")
                seen.add(member.name)
                if link:
                    inventory.record(member)
                with open_source_directory(destination / relative.parent) as target:
                    if member.issym():
                        continue  # install only after the entire archive is verified
                    if member.islnk():
                        original = destination / member.linkname
                        with open_source_directory(original.parent) as parent, open_regular(original.name, dir_fd=parent) as source, \
                                create_private_file(relative.name, dir_fd=target) as output:
                            if fingerprint(source, output) != inventory.files[member.linkname]:
                                raise BackupError('conteúdo de hard link divergente')
                        with open_regular(relative.name, dir_fd=target) as copy:
                            if fingerprint(copy) != inventory.files[member.linkname]:
                                raise BackupError('cópia de hard link divergente')
                    elif member.isdir():
                        os.mkdir(relative.name, mode=0o700, dir_fd=target)
                        directories.add(relative)
                    else:
                        with archive.extractfile(member) as source, create_private_file(relative.name, dir_fd=target) as output:
                            inventory.files[member.name] = fingerprint(source, output)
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
    if inventory.checksum() != links_sha256:
        raise BackupError('inventário de links divergente')
    for name, target in inventory.symbolic.items():
        path = destination / name
        with open_source_directory(path.parent) as parent:
            os.symlink(target, path.name, dir_fd=parent)
            if os.readlink(path.name, dir_fd=parent) != target:
                raise BackupError('link restaurado divergente')


def check_restored_sqlite(tree):
    for path in sorted(tree.rglob("*")):
        if not stat.S_ISREG(path.lstat().st_mode):
            continue
        with open_regular(path) as stream:
            if stream.read(len(SQLITE_HEADER)) != SQLITE_HEADER:
                continue
        uri = f"{path.as_uri()}?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise BackupError(f"PRAGMA integrity_check falhou em {path.relative_to(tree)}")
        print(f"sqlite ok {json.dumps(str(path.relative_to(tree)))}")


def plan_backup(manifest_path):
    """Report what a backup would read, without writing anything."""
    report = []
    for source in read_sources(manifest_path):
        totals = {"name": source.name, "kind": source.kind, "path": str(source.path),
                  "files": 0, "bytes": 0, "symlinks": 0, "sqlite": [], "special": [],
                  "exclusions": {}, "unclassified_links": {}}
        if source.kind == "sqlite":
            totals["files"], totals["bytes"] = 1, sqlite_files(source.path)[0].st_size
        else:
            with open_source_directory(source.path) as fd:
                links = LinkPlan(source, totals)
                entries = directory_entries(source, fd, PurePosixPath(), totals['exclusions'], links, totals)
                for relative, info, stream, database in entries:
                    if stream is not None:
                        totals['files'] += 1
                        totals['bytes'] += info.st_size
                    if database:
                        totals['sqlite'].append(str(relative))
        report.append(totals)
    print(json.dumps({"sources": report, "bytes": sum(item["bytes"] for item in report)}, indent=2))
    if any(item.get('blocked_hardlink_names') for item in report):
        raise BackupError('hard link fora da origem, excluído ou entre perfis; revise st_nlink e blocked_hardlink_names')
    if any(item['special'] or item['unclassified_links'] for item in report):
        raise BackupError('revise special e unclassified_links no relatório')


def publish_status(destination, status_dir, keep=3):
    """Copy only the newest manifests to a tree the monitor account may read."""
    destination, status_dir = destination.absolute(), status_dir.absolute()
    # Compare identities too: spelling may differ on case-insensitive volumes.
    with open_source_directory(destination) as root, open_source_directory(status_dir.parent) as parent:
        if not status_dir.name or any(os.path.samestat(os.fstat(root), p.stat()) for p in status_dir.parents):
            raise BackupError('status e backups exigem árvores separadas')
        try:
            status = os.stat(status_dir.name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISDIR(status.st_mode) or any(
                    os.path.samestat(status, p.stat()) for p in (destination, *destination.parents)):
                raise BackupError('status e backups exigem árvores separadas')
        names = sorted((name for name in os.listdir(root) if STAMP_PATTERN.fullmatch(name)), reverse=True)
    published = []
    for name in names:
        try:
            with open_directory(destination / name) as fd:
                stamp, artifacts = read_backup(fd)
                items = [asdict(item) for item in artifacts]
                for item in items:
                    del item['exclusions']
                    del item['links_sha256']
                payload = json.dumps(dict(format=FORMAT, created_at=stamp, items=items), indent=2).encode()
        except (BackupError, OSError, ValueError):
            continue
        if stamp != name:
            continue
        published.append((name, payload))
        if len(published) == keep:
            break
    with open_source_directory(status_dir.absolute().parent):
        status_dir.mkdir(mode=0o755, exist_ok=True)
    with open_source_directory(status_dir.absolute()) as root:
        os.fchmod(root, 0o755)
    wanted = {name for name, _ in published}
    for name, payload in published:
        folder = status_dir / name
        folder.mkdir(mode=0o755, exist_ok=True)
        with open_source_directory(folder.absolute()) as child:
            os.fchmod(child, 0o755)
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
    with open_source_directory(destination.absolute()) as fd:
        names = sorted((name for name in os.listdir(fd) if STAMP_PATTERN.fullmatch(name)), reverse=True)
    if not names:
        raise BackupError("nenhum backup encontrado no destino")
    print(f"verificando {names[0]}")
    return destination / names[0]


def verify_backup(folder):
    with open_source_directory(folder.absolute()) as fd, tempfile.TemporaryDirectory(prefix="doers-restore-") as temp:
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
                    restore_tar(restored, tree, item.exclusions, item.links_sha256)
                    print(f'exclusões verificadas {len(item.exclusions)}')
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
