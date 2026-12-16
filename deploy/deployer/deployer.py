#!/usr/bin/env python3
"""Process one Doers release request using administrator-owned host settings."""

from __future__ import annotations

import argparse
import ast
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


ROOT_UID = ROOT_GID = 0
MAX_REQUEST = 8 * 1024 * 1024
MAX_HEALTH = 1024 * 1024
HEALTH_SECONDS = 90
TREES = ('backend', 'dist', 'deploy')
COMMIT = re.compile(r'[0-9a-f]{40}')
SHA256 = re.compile(r'[0-9a-f]{64}')
REPOSITORY = r'ghcr\.io/[a-z0-9]+(?:[._-]+[a-z0-9]+)*/[a-z0-9]+(?:[._-]+[a-z0-9]+)*'
IMAGE = re.compile(REPOSITORY + r'@sha256:[0-9a-f]{64}')
UNIT = re.compile(r'[A-Za-z0-9_.:@-]+\.service')
STATUS_FORMAT = 'doers-deployer-status-v1'


class Rejected(Exception):
    """An operational failure with a fixed code safe to put in status.json."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Runner:
    def run(self, args, *, timeout=120, output=None):
        result = subprocess.run(args, stdin=subprocess.DEVNULL, check=True, timeout=timeout,
                                stdout=subprocess.PIPE if output is None else output,
                                stderr=subprocess.DEVNULL)
        return result.stdout if output is None else b''

    def get_json(self, url, host_header, *, timeout):
        headers = {'Accept': 'application/json', 'X-Doers-Client': 'panel'}
        if host_header is not None:
            headers['Host'] = host_header
        opener = build_opener(ProxyHandler({}), NoRedirect())

        def deadline(_signum, _frame):
            raise TimeoutError

        # The worker runs in the main thread. A socket timeout alone would let
        # a slow response consume the whole deadline one read at a time.
        old_handler = signal.signal(signal.SIGALRM, deadline)
        signal.setitimer(signal.ITIMER_REAL, timeout)
        try:
            with opener.open(Request(url, headers=headers), timeout=timeout) as response:
                data = response.read(MAX_HEALTH + 1)
                if len(data) > MAX_HEALTH:
                    raise ValueError('health response too large')
                return response.status, json.loads(data)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old_handler)

    def now(self):
        return datetime.now(timezone.utc)

    def monotonic(self):
        return time.monotonic()

    def sleep(self, seconds):
        time.sleep(seconds)


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def bounded_json(path, limit, *, root_only=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise ValueError('invalid file')
        if root_only and (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) != (
                ROOT_UID, ROOT_GID, 0o600):
            raise PermissionError('invalid ownership or mode')
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError('file too large')
        return json.loads(data, object_pairs_hook=unique_keys)


@dataclass(frozen=True)
class Config:
    platform_root: Path
    git_mirror: Path
    branch: str
    image_repository: str
    compose_file: Path
    compose_service: str
    services: tuple
    protected_services: tuple
    health_url: str
    health_host_header: str | None
    office_db: Path
    keep_releases: int

    @classmethod
    def load(cls, path):
        try:
            data = bounded_json(path, 64 * 1024, root_only=True)
            if not isinstance(data, dict) or data.keys() != cls.__dataclass_fields__.keys():
                raise ValueError
            for key in ('platform_root', 'git_mirror', 'compose_file', 'office_db'):
                value = data[key]
                if (not isinstance(value, str) or not value.startswith('/')
                        or '\0' in value or '..' in Path(value).parts):
                    raise ValueError
                data[key] = Path(value)
            if not matches(r'[A-Za-z0-9_][A-Za-z0-9_./-]*', data['branch']):
                raise ValueError
            parts = data['branch'].split('/')
            if ('..' in data['branch'] or any(
                    not part or part.startswith('.') or part.endswith('.lock') for part in parts)
                    or data['branch'].endswith('.')):
                raise ValueError
            if (not matches(REPOSITORY, data['image_repository'])
                    or not matches(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', data['compose_service'])):
                raise ValueError
            for key in ('services', 'protected_services'):
                items = data[key]
                if (not isinstance(items, list) or any(not matches(UNIT, item) for item in items)
                        or len(set(items)) != len(items)):
                    raise ValueError
                data[key] = tuple(items)
            if not data['services'] or set(data['services']) & set(data['protected_services']):
                raise ValueError
            url = data['health_url']
            if not matches(r'https?://[^\s\x00-\x1f\x7f]+', url):
                raise ValueError
            parsed = urlsplit(url)
            if not parsed.hostname or parsed.username is not None or parsed.fragment:
                raise ValueError
            # Accessing port also validates its syntax and range.
            _ = parsed.port
            host = data['health_host_header']
            if host is not None and not matches(r'[A-Za-z0-9.:[\]_-]+', host):
                raise ValueError
            if type(data['keep_releases']) is not int or data['keep_releases'] < 1:
                raise ValueError
            return cls(**data)
        except (OSError, TypeError, ValueError, RecursionError):
            raise Rejected('invalid_config') from None


def archive_path(name):
    path = PurePosixPath(name)
    if (path.as_posix() != name or not path.parts or path.parts[0] not in TREES
            or any(part in ('.', '..') for part in name.split('/'))
            or any(ord(char) < 32 or char in '\\\x7f' for char in name)):
        raise Rejected('invalid_archive')
    return path


def read_release(path, commit):
    try:
        release = bounded_json(path, MAX_REQUEST)
    except (OSError, ValueError, RecursionError):
        raise Rejected('invalid_request') from None
    fields = {'format', 'commit', 'created_at', 'control_protocol', 'panel_image', 'files'}
    if (not isinstance(release, dict) or release.keys() != fields
            or release['format'] != 'doers-release-v1' or release['commit'] != commit
            or not matches(COMMIT, commit) or not matches(IMAGE, release['panel_image'])
            or type(release['control_protocol']) is not int or release['control_protocol'] < 1
            or not matches(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z',
                           release['created_at'])):
        raise Rejected('invalid_release')
    try:
        datetime.strptime(release['created_at'], '%Y-%m-%dT%H:%M:%SZ')
        files = release['files']
        if not isinstance(files, dict) or 'backend/service_protocol.py' not in files:
            raise ValueError
        for name, digest in files.items():
            if len(archive_path(name).parts) < 2 or not matches(SHA256, digest):
                raise ValueError
    except (ValueError, Rejected):
        raise Rejected('invalid_release') from None
    return release


def control_protocol(root):
    try:
        tree = ast.parse((root / 'backend/service_protocol.py').read_bytes())
        values = []
        for node in tree.body:
            if isinstance(node, ast.Assign):
                targets = node.targets
            elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
                targets = [node.target]
            else:
                continue
            if any(isinstance(target, ast.Name) and target.id == 'CONTROL_PROTOCOL'
                   for target in targets):
                values.append(node.value if not isinstance(node, ast.AugAssign) else None)
        if (len(values) == 1 and isinstance(values[0], ast.Constant)
                and type(values[0].value) is int and values[0].value > 0):
            return values[0].value
    except (OSError, SyntaxError, ValueError, RecursionError):
        pass
    raise Rejected('invalid_protocol')


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write(path, data, mode, *, owner=None):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            if owner is not None and (os.geteuid(), os.getegid()) != owner:
                os.fchown(stream.fileno(), *owner)
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
            sync_directory(path.parent)
        finally:
            temporary.unlink(missing_ok=True)


def write_json(path, data, mode):
    atomic_write(path, (json.dumps(data, indent=2, sort_keys=True) + '\n').encode(), mode)


def swap_link(path, target):
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        temporary = Path(directory) / 'app'
        temporary.symlink_to(target)
        os.replace(temporary, path)
        sync_directory(path.parent)


def trusted(path, *, directory=False, allowed_write=0):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(info.st_mode) or info.st_uid != ROOT_UID or info.st_mode & (0o022 & ~allowed_write):
        raise Rejected('unsafe_host_path')
    return info


def mapping_key(line):
    match = re.match(r'^([ ]*)([A-Za-z0-9_.-]+):(?=[ \t\r\n]|$)', line)
    if match:
        return len(match[1]), match[2], line[match.end():].strip()
    return None


def mapping_entry(lines, start, end, parent_indent, name):
    children = []
    for index in range(start, end):
        line = lines[index]
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        indent = len(line) - len(line.lstrip(' '))
        if indent <= parent_indent:
            end = index
            break
        children.append((indent, index))
    if not children:
        raise Rejected('invalid_compose')
    indent = min(depth for depth, _ in children)
    entries = [(index, mapping_key(lines[index])) for depth, index in children if depth == indent]
    if any(key is None for _, key in entries):
        raise Rejected('invalid_compose')
    found = [(index, key[2]) for index, key in entries if key[1] == name]
    if len(found) != 1:
        raise Rejected('invalid_compose')
    index, value = found[0]
    return index, next((sibling for sibling, _ in entries if sibling > index), end), indent, value


@dataclass
class ComposeImage:
    lines: list
    index: int
    image: str
    info: os.stat_result

    @classmethod
    def load(cls, path, service):
        info = trusted(path)
        lines = path.read_bytes().decode('utf-8').splitlines(keepends=True)
        start, end, indent, value = mapping_entry(lines, 0, len(lines), -1, 'services')
        if value and not value.startswith('#'):
            raise Rejected('invalid_compose')
        start, end, indent, value = mapping_entry(lines, start + 1, end, indent, service)
        if value and not value.startswith('#'):
            raise Rejected('invalid_compose')
        index, _, _, value = mapping_entry(lines, start + 1, end, indent, 'image')
        # A literal image scalar, optionally quoted and followed by a comment.
        match = re.fullmatch(r"""(["']?)([A-Za-z0-9_.:/@-]+)\1(?:[ \t]+#.*)?""", value)
        if match is None:
            raise Rejected('invalid_compose')
        return cls(lines, index, match[2], info)

    @property
    def original_line(self):
        return self.lines[self.index]

    def write(self, path, image=None):
        lines = self.lines.copy()
        if image is not None:
            start = self.original_line.index(':') + 1
            prefix, value = self.original_line[:start], self.original_line[start:]
            lines[self.index] = prefix + value.replace(self.image, image, 1)
        atomic_write(path, ''.join(lines).encode(), stat.S_IMODE(self.info.st_mode),
                     owner=(self.info.st_uid, self.info.st_gid))


def office_busy(path):
    run_terminal = ('completed', 'failed', 'cancelled', 'interrupted')
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=3)) as db:
            db.execute('BEGIN')
            busy = []
            for table, column, terminal in (
                    ('office_runs', 'status', run_terminal),
                    ('office_work_executions', 'state', (*run_terminal, 'superseded'))):
                parameters = ','.join('?' for _ in terminal)
                busy.append(db.execute(
                    f'SELECT 1 FROM {table} '
                    f'WHERE {column} IS NULL OR {column} NOT IN ({parameters}) LIMIT 1',
                    terminal).fetchone() is not None)
            return any(busy)
    except sqlite3.Error:
        raise Rejected('office_db_unavailable') from None


class Deployer:
    def __init__(self, config, runner):
        self.config = config
        self.runner = runner
        self.app = config.platform_root / 'app'
        self.releases = config.platform_root / 'releases'
        self.state = config.platform_root / 'deployer'
        self.requests = self.state / 'requests'
        self.private = self.state / 'private'
        self.pending = self.private / 'pending'
        self.status_path = self.state / 'status.json'

    def status(self, state, *, commit=None, previous_commit=None, panel_image=None, reason=None):
        data = {'format': STATUS_FORMAT, 'state': state, 'commit': commit,
                'previous_commit': previous_commit, 'panel_image': panel_image, 'reason': reason,
                'updated_at': self.runner.now().astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
        write_json(self.status_path, data, 0o644)
        return data

    def command(self, argv, reason, *, timeout=120, output=None):
        try:
            return self.runner.run(argv, timeout=timeout, output=output)
        except (OSError, subprocess.SubprocessError):
            raise Rejected(reason) from None

    def verify(self, release, staging):
        config = self.config
        trusted(config.git_mirror, directory=True)
        git = ['git', '-C', str(config.git_mirror)]
        remote_branch = f'refs/remotes/origin/{config.branch}'
        commit = release['commit']
        self.command([*git, 'fetch', '--no-tags', 'origin',
                      f'+refs/heads/{config.branch}:{remote_branch}'], 'git_fetch_failed')
        self.command([*git, 'merge-base', '--is-ancestor', commit, remote_branch],
                     'commit_outside_branch')
        if self.command([*git, 'cat-file', '-t', commit], 'git_commit_failed').strip() != b'commit':
            raise Rejected('invalid_git_commit')

        entries = self.command([*git, 'ls-tree', '-r', '-z', '--full-tree', commit, '--', *TREES],
                               'git_tree_failed')
        tracked = set()
        try:
            for entry in entries.rstrip(b'\0').split(b'\0'):
                metadata, name = entry.decode('utf-8').split('\t', 1)
                mode, kind, _ = metadata.split()
                if mode not in ('100644', '100755') or kind != 'blob':
                    raise Rejected('invalid_git_tree')
                archive_path(name)
                tracked.add(name)
        except ValueError:
            raise Rejected('invalid_git_tree') from None
        if tracked != release['files'].keys():
            raise Rejected('files_mismatch')

        with tempfile.TemporaryFile(dir=self.private) as archive:
            self.command([*git, 'archive', '--format=tar', commit, *TREES],
                         'git_archive_failed', output=archive)
            archive.seek(0)
            extract_verified(archive, staging, release['files'])
        if control_protocol(staging) != release['control_protocol']:
            raise Rejected('protocol_mismatch')
        image = release['panel_image']
        if image.split('@', 1)[0] != config.image_repository:
            raise Rejected('image_repository_mismatch')
        self.command(['docker', 'pull', image], 'image_pull_failed', timeout=300)
        revision = self.command(['docker', 'image', 'inspect', '--format',
                                 '{{ index .Config.Labels "org.opencontainers.image.revision" }}',
                                 image], 'image_inspect_failed')
        if revision.strip() != commit.encode():
            raise Rejected('image_revision_mismatch')

    def unit(self, name, timeout=5):
        output = self.command(['systemctl', 'show', '--property=Id', '--property=ActiveState',
                               '--property=MainPID', '--', name], 'service_query_failed',
                              timeout=timeout)
        values = dict(line.split(b'=', 1) for line in output.splitlines() if b'=' in line)
        if values.get(b'Id') != name.encode():
            raise Rejected('noncanonical_service')
        return values

    def protected(self):
        result = {}
        for name in self.config.protected_services:
            values = self.unit(name)
            pid = values.get(b'MainPID', b'')
            if values.get(b'ActiveState') != b'active' or not pid.isdigit() or int(pid) == 0:
                raise Rejected('protected_service_changed')
            result[name] = pid
        return result

    def ensure_protected(self, before):
        if self.protected() != before:
            raise Rejected('protected_service_changed')

    def restart(self, *, best_effort=False):
        failure = None
        for name in self.config.services:
            try:
                self.command(['systemctl', 'restart', '--', name], 'service_restart_failed')
            except Rejected as error:
                if not best_effort:
                    raise
                failure = error
        self.command(['docker', 'compose', '--file', str(self.config.compose_file),
                      'up', '-d', '--no-deps', self.config.compose_service], 'panel_restart_failed',
                     timeout=180)
        if failure is not None:
            raise failure

    def health(self, protocol):
        deadline = self.runner.monotonic() + HEALTH_SECONDS

        def timeout():
            remaining = deadline - self.runner.monotonic()
            if remaining <= 0:
                raise Rejected('healthcheck_failed')
            return min(5, remaining)

        while self.runner.monotonic() < deadline:
            try:
                if all(self.unit(name, timeout())[b'ActiveState'] == b'active'
                       for name in self.config.services):
                    code, data = self.runner.get_json(self.config.health_url,
                                                      self.config.health_host_header,
                                                      timeout=timeout())
                    protocol_health = data['control_protocol']
                    expected = protocol_health['expected']
                    if (code == 200 and protocol_health['compatible'] is True
                            and type(expected) is int and expected == protocol
                            and self.runner.monotonic() < deadline):
                        return
            except (Rejected, OSError, ValueError, TypeError, KeyError, RecursionError):
                pass
            remaining = deadline - self.runner.monotonic()
            if remaining > 0:
                self.runner.sleep(min(2, remaining))
        raise Rejected('healthcheck_failed')

    def active_app(self):
        if not self.app.is_symlink():
            raise Rejected('app_not_symlink')
        target = os.readlink(self.app)
        current = self.app.resolve(strict=True)
        trusted(current, directory=True)
        commit = (current.name if self.releases.resolve() == current.parent
                  and matches(COMMIT, current.name) else None)
        return target, current, commit

    def promote(self, staging, destination, files):
        if destination.exists() or destination.is_symlink():
            trusted(destination, directory=True)
            verify_installed(destination, files)
            return False
        staging.rename(destination)
        sync_directory(self.releases)
        return True

    def prune(self, current, previous):
        releases = [entry for entry in self.releases.iterdir()
                    if matches(COMMIT, entry.name) and stat.S_ISDIR(entry.lstat().st_mode)]
        root = self.releases.resolve()
        keep = {entry.resolve() for entry in (current, previous) if entry.resolve().parent == root}
        for entry in sorted(releases, key=lambda path: (path.stat().st_mtime_ns, path.name), reverse=True):
            if entry.resolve() in keep:
                continue
            if len(keep) < self.config.keep_releases:
                keep.add(entry.resolve())
            else:
                shutil.rmtree(entry)

    def deploy(self, release, staging, current, old_target, compose, before, fields):
        new = self.releases / release['commit']
        old_protocol = control_protocol(current)
        snapshot = {'app_target': old_target, 'compose_image_line': compose.original_line,
                    'control_protocol': old_protocol}
        write_json(self.private / 'rollback.json', snapshot, 0o600)
        (self.state / ('ack-' + release['commit'])).unlink(missing_ok=True)
        self.status('running', **fields)
        promoted = self.promote(staging, new, release['files'])
        restarting = False
        try:
            # A replace can succeed before fsync raises, so restore on any error here.
            swap_link(self.app, new)
            compose.write(self.config.compose_file, release['panel_image'])
            self.ensure_protected(before)
            if office_busy(self.config.office_db):
                raise Rejected('busy_retry')
            restarting = True
            self.restart()
            self.health(release['control_protocol'])
            self.ensure_protected(before)
            write_json(self.private / 'previous.json',
                       {'commit': release['commit'], 'previous_commit': fields['previous_commit']},
                       0o600)
        except (Rejected, OSError) as error:
            reason = str(error) if isinstance(error, Rejected) else 'host_write_failed'
            try:
                if restarting and office_busy(self.config.office_db):
                    raise Rejected('busy_retry')
                swap_link(self.app, old_target)
                compose.write(self.config.compose_file)
                if reason != 'busy_retry':
                    rollback_before = self.protected()
                    if restarting:
                        self.restart(best_effort=True)
                    self.health(old_protocol)
                    self.ensure_protected(rollback_before)
            except (Rejected, OSError):
                return 'failed_needs_operator', reason
            if promoted:
                shutil.rmtree(new, ignore_errors=True)
            return ('idle' if reason == 'busy_retry' else 'rolled_back'), reason

        try:
            self.prune(new, current)
        except OSError:
            # Retention failure cannot make a healthy release unsafe to use.
            return 'published', 'retention_failed'
        return 'published', None

    def request_status(self, request):
        commit = request.stem
        if not matches(COMMIT, commit):
            return 'rejected', 'invalid_request', {}
        fields = {'commit': commit}
        try:
            release = read_release(request, commit)
            fields['panel_image'] = release['panel_image']
            old_target, current, previous = self.active_app()
            compose = ComposeImage.load(self.config.compose_file, self.config.compose_service)
            if previous == commit:
                recorded = self.private / 'previous.json'
                if recorded.exists():
                    versions = bounded_json(recorded, 4096, root_only=True)
                    if versions.get('commit') == commit and matches(COMMIT, versions.get('previous_commit')):
                        fields['previous_commit'] = versions['previous_commit']
                if compose.image != release['panel_image']:
                    raise Rejected('active_image_mismatch')
                if (release['panel_image'].split('@', 1)[0] != self.config.image_repository
                        or control_protocol(current) != release['control_protocol']):
                    raise Rejected('active_release_mismatch')
                before = self.protected()
                self.health(release['control_protocol'])
                self.ensure_protected(before)
                return 'published', None, fields

            fields['previous_commit'] = previous
            staging = self.releases / (commit + '.staging')
            if staging.exists():
                trusted(staging, directory=True)
                shutil.rmtree(staging)
            staging.mkdir(mode=0o755)
            try:
                self.verify(release, staging)
                before = self.protected()
                for name in self.config.services:
                    self.unit(name)
                if office_busy(self.config.office_db):
                    return 'idle', 'busy_retry', fields
                state, reason = self.deploy(release, staging, current, old_target, compose, before, fields)
                return state, reason, fields
            finally:
                if staging.is_dir():
                    # The next attempt can remove any leftover staging directory.
                    shutil.rmtree(staging, ignore_errors=True)
        except Rejected as error:
            return 'rejected', str(error), fields
        except (OSError, ValueError, RuntimeError):
            return 'rejected', 'host_state_unavailable', fields

    def recover(self, status):
        state, commit = status['state'], status['commit']
        if state not in ('running', 'failed_needs_operator'):
            return True
        fields = {'commit': commit if matches(COMMIT, commit) else None,
                  'previous_commit': status['previous_commit'] if matches(COMMIT, status['previous_commit']) else None,
                  'panel_image': status['panel_image'] if matches(IMAGE, status['panel_image']) else None}
        if fields['commit'] is None:
            raise Rejected('invalid_status')
        if state == 'running':
            self.status('failed_needs_operator', **fields, reason='interrupted_deploy')
            return False
        ack = self.state / ('ack-' + commit)
        try:
            info = ack.lstat()
        except FileNotFoundError:
            return False
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) != (ROOT_UID, ROOT_GID, 0o600)):
            return False
        (self.pending / (commit + '.json')).unlink(missing_ok=True)
        ack.unlink()
        self.status('idle')
        return True

    @staticmethod
    def queued(directory):
        return sorted(entry for entry in directory.iterdir()
                      if not entry.name.startswith('.') and entry.name.endswith('.json')
                      and not stat.S_ISDIR(entry.lstat().st_mode))

    def claim(self):
        existing = self.queued(self.pending)
        if existing:
            return existing[0]
        with os.scandir(self.requests) as entries:
            names = sorted(entry.name for entry in entries
                           if not entry.name.startswith('.') and entry.name.endswith('.json')
                           and not entry.is_dir(follow_symlinks=False))
        for name in names:
            request = self.pending / name
            try:
                os.rename(self.requests / name, request)
            except (FileNotFoundError, IsADirectoryError):
                continue
            sync_directory(self.pending)
            sync_directory(self.requests)
            # A writer can swap an entry while it is still in the public inbox.
            if not stat.S_ISDIR(request.lstat().st_mode):
                return request
        return None

    def process(self):
        for directory in (self.config.platform_root, self.state, self.releases):
            trusted(directory, directory=True)
        trusted(self.requests, directory=True, allowed_write=0o020)
        for directory in (self.private, self.pending):
            directory.mkdir(mode=0o700, exist_ok=True)
            if stat.S_IMODE(trusted(directory, directory=True).st_mode) != 0o700:
                raise Rejected('unsafe_host_path')
        with (self.private / 'lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                previous = bounded_json(self.status_path, 4096)
            except FileNotFoundError:
                previous = self.status('idle')
            if previous['format'] != STATUS_FORMAT:
                raise Rejected('invalid_status')
            if not self.recover(previous):
                return None

            request = self.claim()
            if request is None:
                return None
            state, reason, fields = self.request_status(request)
            if state != 'idle':
                request.unlink()
                sync_directory(self.pending)
            return self.status(state, **fields, reason=reason)


def extract_verified(archive, staging, files):
    seen = set()
    try:
        with tarfile.open(fileobj=archive, mode='r:') as tar:
            for member in tar:
                name = archive_path(member.name)
                destination = staging.joinpath(*name.parts)
                if member.name in seen:
                    raise Rejected('invalid_archive')
                seen.add(member.name)
                if member.isdir() and member.name not in files:
                    destination.mkdir(mode=0o755, parents=True, exist_ok=True)
                    continue
                if not member.isfile() or len(name.parts) < 2:
                    raise Rejected('invalid_archive')
                if member.name not in files:
                    raise Rejected('files_mismatch')
                destination.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
                with tar.extractfile(member) as source, destination.open('xb') as target:
                    shutil.copyfileobj(source, target)
                destination.chmod(0o755 if member.mode & 0o111 else 0o644)
                with destination.open('rb') as stream:
                    if hashlib.file_digest(stream, 'sha256').hexdigest() != files[member.name]:
                        raise Rejected('files_mismatch')
    except (tarfile.TarError, EOFError):
        raise Rejected('invalid_archive') from None
    if not files.keys() <= seen:
        raise Rejected('files_mismatch')


def verify_installed(destination, files):
    seen = set()
    for directory, subdirs, names in os.walk(destination):
        root = Path(directory)
        for name in subdirs:
            trusted(root / name, directory=True)
        for name in names:
            path = root / name
            trusted(path)
            relative = path.relative_to(destination).as_posix()
            if relative not in files:
                raise Rejected('release_directory_mismatch')
            with path.open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != files[relative]:
                    raise Rejected('release_directory_mismatch')
            seen.add(relative)
    if files.keys() != seen:
        raise Rejected('release_directory_mismatch')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, default=Path('/etc/doers/deployer.json'))
    args = parser.parse_args()
    try:
        if os.geteuid() != ROOT_UID:
            raise Rejected('root_required')
        Deployer(Config.load(args.config), Runner()).process()
    except Rejected as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        print('host_state_unavailable', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
