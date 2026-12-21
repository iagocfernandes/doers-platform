"""One-pass rehearsal of the exact tar layout written by offsite.write_tar."""
from contextlib import closing, contextmanager
import gzip
import hashlib
import io
import json
import os
from pathlib import PurePosixPath
import sqlite3
import stat
import tarfile

import backup
from backup import BackupError, collision_key


MAX_MANIFEST = 4 * 1024**2
MAX_POLICY = 256 * 1024
MAX_ARTIFACTS = 1024
MAX_EXCLUSIONS = 20000
MAX_MEMBERS = 100000
MAX_NAMES = 16 * 1024**2
MAX_PATH = 4096
MAX_PAX = 8192


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise BackupError('chave JSON repetida')
    return result


def read_json(source, limit):
    raw = source.read(limit + 1)
    # Conservative bound even for arrays of tiny values, before building Python objects.
    if len(raw) > limit or sum(raw.count(c) for c in (b',', b'{', b'[')) > 65536:
        raise BackupError('limite de metadados JSON excedido')
    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object)
    except RecursionError:
        raise BackupError('JSON profundo demais') from None


def valid_path(name):
    return (isinstance(name, str) and len(name.encode()) <= MAX_PATH
            and name.count('/') < 128 and backup.safe_path(name))


def read_policy(path):
    if path is None:
        return {}
    with backup.open_source_directory(path.absolute().parent) as parent, \
            backup.open_regular(path.name, dir_fd=parent) as source:
        policy = read_json(source, MAX_POLICY)
    if not isinstance(policy, dict) or not policy or len(policy) > MAX_ARTIFACTS:
        raise BackupError('política SQLite inválida')
    result = {}
    for filename, paths in policy.items():
        if (not filename.endswith('.tar.gz') or not backup.valid_name_and_kind(filename.removesuffix('.tar.gz'), 'directory')
                or not isinstance(paths, list) or not paths or not all(map(valid_path, paths))
                or len(set(map(collision_key, paths))) != len(paths)):
            raise BackupError('artefato ou caminhos inválidos na política SQLite')
        result[filename] = set(paths)
    return result


def read_manifest(source, policy):
    manifest = read_json(source, MAX_MANIFEST)
    entries = manifest.get('items') if isinstance(manifest, dict) else None
    if not isinstance(entries, list) or len(entries) > MAX_ARTIFACTS:
        raise BackupError('inventário inválido ou grande demais')
    count = 0
    for entry in entries:
        excluded = entry.get('exclusions', {}) if isinstance(entry, dict) else None
        if not isinstance(excluded, dict) or not all(map(valid_path, excluded)):
            raise BackupError('exclusões inválidas')
        count += len(excluded)
        if count > MAX_EXCLUSIONS:
            raise BackupError('limite de exclusões excedido')
    stamp, items = backup.parse_manifest(manifest)
    if policy and (manifest.get('exclusion_policy') != 'explicit-v1'
                   or not policy.keys() <= {item.file for item in items if item.kind == 'directory'}):
        raise BackupError('faltam artefatos esperados ou inventário explícito')
    return stamp, items


class CapacityError(BackupError):
    """Only static, aggregate diagnostics safe for the capacity CLI."""


class Inventory:
    def __init__(self, tier='standard'):
        self.tier = tier
        self.member_limit, self.byte_limit = {
            'standard': (MAX_MEMBERS, MAX_NAMES),
            'expanded': (130000, 32 << 20),
        }[tier]
        self.members = self.names = self.pax = 0

    def add_member(self):
        self.members += 1
        if self.members > self.member_limit:
            raise CapacityError('limite de membros tar excedido')

    def charge(self, size, pax=False):
        if pax:
            self.pax += size
        self.names += size
        if self.names > self.byte_limit:
            raise CapacityError('limite de nomes e metadados tar excedido')

    def report(self, fd, args, peak):
        needed, margin = check_space(fd, args.budget_bytes, args.reserve_bytes, peak)
        return dict(capacity_class=self.tier, members=self.members, name_bytes=self.names - self.pax,
                    pax_bytes=self.pax, remaining_members=self.member_limit - self.members,
                    remaining_name_pax_bytes=self.byte_limit - self.names, peak_payload_bytes=peak,
                    allocation_bytes=needed, budget_margin_bytes=args.budget_bytes - needed,
                    disk_margin_bytes=margin)


class LimitedInfo(tarfile.TarInfo):
    # CPython tarfile processes extension payloads *before* returning a member.
    # Guard that dispatch, including the first header and recursive PAX reads.
    def _proc_member(self, archive):
        if self.type == tarfile.XHDTYPE:
            if archive.in_pax or not 0 < self.size <= MAX_PAX:
                raise BackupError('extensão PAX inválida')
            archive.inventory.charge(self.size, pax=True)
            archive.in_pax = True
            try:
                member = super()._proc_member(archive)
                fields = member.pax_headers
                allowed = {'path', 'size', 'mtime'}
                if member.issym() or member.islnk():
                    allowed.update({'linkpath', 'DOERS.link'})
                if (fields.keys() - allowed
                        or ('size' in fields and fields['size'] != str(member.size))
                        or (member.isfile() and fields.get('path', member.name) != member.name)):
                    raise BackupError('campos PAX inválidos')
                return member
            finally:
                archive.in_pax = False
        if self.type not in (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.DIRTYPE, tarfile.SYMTYPE, tarfile.LNKTYPE):
            raise BackupError('tipo de cabeçalho tar não permitido')
        archive.inventory.add_member()
        return super()._proc_member(archive)

    def _proc_gnusparse_10(self, *args):
        # Unlike sparse 0.x this reads an additional map from the data stream.
        raise BackupError('mapa sparse não permitido')


class LimitedTar(tarfile.TarFile):
    def __init__(self, *args, inventory, **kwargs):
        self.inventory = inventory
        self.in_pax = False
        super().__init__(*args, tarinfo=LimitedInfo, **kwargs)

    def next(self):
        member = super().next()
        if member is not None and self.members:  # not a replay of firstmember
            self.inventory.charge(len(member.name.encode()))
            self.members.clear()  # no links or lookups; discard TarInfo/PAX dictionaries
        return member


class HeaderEstimate:
    """Sink for backup.add_directory. No payload or snapshot is copied."""
    def __init__(self, inventory):
        self.inventory = inventory
        self.peak = 0

    def addfile(self, member, stream=None):
        # Parse the real PAX serialization, including link proofs (fixed-width
        # digest), directory slashes, UTF-8 and numeric overflow records.
        header = member.tobuf(format=tarfile.PAX_FORMAT)
        with LimitedTar.open(fileobj=io.BytesIO(header), mode='r|', inventory=self.inventory) as archive:
            parsed = archive.next()
            if not valid_path(parsed.name) or len(parsed.linkname.encode()) > MAX_PATH:
                raise BackupError('entrada inválida')
        self.peak = max(self.peak, member.size)


def estimate(args, wrapper):
    inventory = Inventory(args.capacity_class or 'standard')
    sink = HeaderEstimate(inventory)
    stamp = '20000101T000000.000000Z'  # fixed width; artifact sizes unknown before compression
    sink.addfile(wrapper(stamp, backup.MANIFEST, 0))
    sources = backup.read_sources(args.manifest)
    if len(sources) > MAX_ARTIFACTS:
        raise BackupError('inventário grande demais')
    excluded = 0
    for source in sources:
        size = 0
        if source.kind == 'sqlite':
            size = backup.sqlite_files(source.path)[0].st_size
        else:
            exclusions = {}
            with backup.open_source_directory(source.path) as fd:
                backup.add_directory(sink, fd, source, exclusions, None, backup.LinkPlan(source))
            excluded += len(exclusions)
            if excluded > MAX_EXCLUSIONS:
                raise BackupError('limite de exclusões excedido')
        sink.addfile(wrapper(stamp, source.name + backup.EXTENSIONS[source.kind], size))
    with backup.open_source_directory(args.into.absolute()) as fd:
        return dict(mode='source-estimate', verified=False, artifacts=len(sources), exclusions=excluded,
                    **inventory.report(fd, args, sink.peak))


class TarReader:
    """Track padding even when tarfile reads ahead or silently stops on a bad header."""
    def __init__(self, stream):
        self.stream = stream
        self.total = self.last_data = 0

    def read(self, n):
        block = self.stream.read(n)
        used = len(block.rstrip(b'\0'))
        if used:
            self.last_data = self.total + used
        self.total += len(block)
        return block


@contextmanager
def checked_tar(stream, inventory=None):
    reader = TarReader(stream)
    with LimitedTar.open(fileobj=reader, mode='r|', inventory=inventory or Inventory()) as archive:
        yield archive
        # Both writers use tarfile's two zero blocks and whole final record.
        end = archive.offset + 2 * tarfile.BLOCKSIZE
        expected = end + (-end % tarfile.RECORDSIZE)
        while reader.read(backup.CHUNK_SIZE):  # also checks gzip CRC and EOF
            if reader.total > expected:
                raise BackupError('dados após o fim do tar')
        if reader.total != expected or reader.last_data > archive.offset:
            raise BackupError('fim do tar inválido ou truncado')


class DigestReader:
    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()
        self.size = 0

    def read(self, n):
        data = self.stream.read(n)
        self.digest.update(data)
        self.size += len(data)
        return data


def check_space(fd, budget, reserve, size):
    fs = os.fstatvfs(fd)
    unit = fs.f_frsize  # allocation unit, not preferred I/O size
    needed = size + (-size % unit)
    if needed > budget:
        raise CapacityError('membro excede o orçamento de disco')
    if fs.f_bavail * fs.f_frsize < reserve + needed + unit:
        raise CapacityError('espaço livre insuficiente para manter a reserva')
    return needed, fs.f_bavail * unit - reserve - needed - unit


class Scratch:
    def __init__(self, args, fd):
        self.args = args
        self.fd = fd
        self.files = self.sqlite = self.peak = 0

    def check_file(self, source, size, require_sqlite=False):
        def room(n):
            check_space(self.fd, self.args.budget_bytes, self.args.reserve_bytes, n)

        room(size)
        digest = hashlib.sha256()
        name = '.check-' + os.urandom(16).hex()
        output = backup.create_private_file(name, dir_fd=self.fd)
        try:
            with output:
                remaining = size
                while remaining:
                    data = source.read(min(remaining, backup.CHUNK_SIZE))
                    if not data:
                        raise BackupError('arquivo truncado')
                    room(remaining)
                    digest.update(data)
                    output.write(data)
                    output.flush()
                    remaining -= len(data)
                os.fsync(output.fileno())
            room(0)
            self.peak = max(self.peak, size)
            self.files += 1
            with backup.open_regular(name, dir_fd=self.fd) as copy:
                database = backup.is_sqlite(copy)
                if backup.fingerprint(copy) != (size, digest.hexdigest()):
                    raise BackupError('temporário diverge do conteúdo recebido')
                if require_sqlite and not database:
                    raise BackupError('cabeçalho SQLite inválido')
                if database:
                    path = self.args.into.absolute() / name
                    if not os.path.samestat(path.lstat(), os.fstat(copy.fileno())):
                        raise BackupError('temporário alterado')
                    with closing(sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
                        db.execute('PRAGMA temp_store=MEMORY')
                        if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                            raise BackupError('PRAGMA integrity_check falhou')
                    self.sqlite += 1
                return database
        finally:
            os.unlink(name, dir_fd=self.fd)


def check_member(member):
    if (not valid_path(member.name) or member.linkname or member.size < 0
            or member.sparse is not None or member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.DIRTYPE)
            or (member.isdir() and member.size)):
        raise BackupError('entrada insegura no tar')


def check_tree(source, exclusions, scratch, required, inventory, links_sha256=None):
    links = backup.LinkInventory()
    directories = {''}
    excluded = set(map(collision_key, exclusions))
    if len(excluded) != len(exclusions):
        raise BackupError('exclusões colidem')
    seen = set()
    databases = set()
    with gzip.GzipFile(fileobj=source, mode='rb') as compressed, checked_tar(compressed, inventory) as archive:
        while (member := archive.next()) is not None:
            if member.issym() or member.islnk():
                if not valid_path(member.name) or len(member.linkname.encode()) > MAX_PATH:
                    raise BackupError('link inválido')
                links.record(member)
            else:
                check_member(member)
            parent = member.name.rpartition('/')[0]
            key = collision_key(member.name)
            if parent not in directories or key in seen or key in excluded:
                raise BackupError('entrada repetida, excluída ou sem pai no tar')
            seen.add(key)
            if member.issym() or member.islnk():
                continue
            if member.isdir():
                directories.add(member.name)
            else:
                with archive.extractfile(member) as data:
                    reader = DigestReader(data)
                    if scratch.check_file(reader, member.size, require_sqlite=member.name in required):
                        databases.add(key)
                        required.discard(member.name)
                    links.files[member.name] = reader.size, reader.digest.hexdigest()
    if links.checksum() != links_sha256:
        raise BackupError('inventário de links divergente')
    if required:
        raise BackupError('banco SQLite esperado ausente')
    if any(backup.sqlite_sidecar(key, databases) for key in seen):
        raise BackupError('auxiliar SQLite não consolidado')


def verify(stream, args, policy):
    expected = sum(map(len, policy.values()))
    inventory = Inventory(getattr(args, 'capacity_class', None) or 'standard')
    with backup.open_source_directory(args.into.absolute()) as fd, checked_tar(stream, inventory) as archive:
        check_space(fd, args.budget_bytes, args.reserve_bytes, 0)
        info = os.fstat(fd)
        if stat.S_IMODE(info.st_mode) != 0o700 or info.st_uid != os.geteuid():
            raise BackupError('use diretório próprio 0700')
        scratch = Scratch(args, fd)
        first = archive.next()
        if first is None:
            raise BackupError('manifesto ausente')
        check_member(first)
        if first.isdir() or first.size > MAX_MANIFEST:
            raise BackupError('manifesto inválido ou grande demais')
        with archive.extractfile(first) as data:
            stamp, items = read_manifest(data, policy)
        if first.name != f'{stamp}/{backup.MANIFEST}' or args.object.split(':', 1)[1].split('/')[-1] != stamp + '.tar.age':
            raise BackupError('identificação do backup divergente')
        pending = {item.file: item for item in items}
        while (member := archive.next()) is not None:
            check_member(member)
            item = pending.pop(PurePosixPath(member.name).name, None)
            if (not item or member.name != f'{stamp}/{item.file}' or member.isdir() or member.size != item.size):
                raise BackupError('inventário ou tamanho divergente')
            with archive.extractfile(member) as data:
                raw = DigestReader(data)
                if item.kind == 'sqlite':
                    scratch.check_file(raw, item.size, require_sqlite=True)
                else:
                    check_tree(raw, item.exclusions, scratch, policy.get(item.file, set()), archive.inventory, item.links_sha256)
                if raw.size != item.size or raw.digest.hexdigest() != item.sha256:
                    raise BackupError('tamanho ou SHA-256 divergente')
        if pending:
            raise BackupError('backup incompleto')
        totals = inventory.report(fd, args, scratch.peak)
    mode = 'progressive-sqlite-policy' if policy else 'progressive-check'
    return dict(mode=mode, required_sqlite=expected, backup=stamp, artifacts=len(items), files=scratch.files,
                sqlite=scratch.sqlite, **totals,
                exclusions=sum(len(item.exclusions) for item in items))
