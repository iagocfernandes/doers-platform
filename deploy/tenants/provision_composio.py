#!/usr/bin/env python3
"""Root-only, opt-in Composio project provisioning. Never prints provider responses."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import uuid
import httpx

BASE = 'https://backend.composio.dev/api/v3.1/org/owner/project'
PROJECT = re.compile(r'pr_[A-Za-z0-9_-]{1,120}\Z')
KEY = re.compile(r'[A-Za-z0-9_-]{16,256}\Z')

class ProvisionError(Exception):
    pass


def safe_path(path):
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts:
        raise ProvisionError('invalid_path')
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ProvisionError('symlink_rejected')
    return path


def read_file(path, private=False):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 1024 * 1024:
            raise ProvisionError('invalid_file')
        if private and (stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.geteuid()):
            raise ProvisionError('private_file_permissions')
        return os.read(fd, 1024 * 1024 + 1).decode()
    finally:
        os.close(fd)


def validate(org, root):
    if str(uuid.UUID(org)) != org:
        raise ProvisionError('invalid_organization')
    root = safe_path(root)
    if root.name in ('', 'config') or not root.is_dir():
        raise ProvisionError('invalid_tenant_root')
    config = safe_path(root / 'config')
    binding = json.loads(read_file(config / 'integration.json'))
    if binding.get('organization_id') != org:
        raise ProvisionError('tenant_identity_mismatch')
    uuid.UUID(binding['agent_id'])
    read_file(config / 'runtime.env')
    return root


def private_file(path):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.geteuid():
        os.close(fd)
        raise ProvisionError('private_file_permissions')
    return fd


class API:
    def __init__(self, key, transport=None):
        self.client = httpx.Client(timeout=httpx.Timeout(10, connect=3), follow_redirects=False,
                                  trust_env=False, transport=transport, headers={'x-org-api-key': key})
    def request(self, method, suffix, **kwargs):
        try:
            with self.client.stream(method, BASE + suffix, **kwargs) as response:
                if response.status_code not in (200, 201):
                    raise ProvisionError('provider_request_failed')
                raw = bytearray()
                for chunk in response.iter_bytes():
                    raw.extend(chunk)
                    if len(raw) > 1024 * 1024:
                        raise ProvisionError('provider_response_invalid')
                value = json.loads(raw)
                if not isinstance(value, dict):
                    raise ProvisionError('provider_response_invalid')
                return value
        except (httpx.HTTPError, ValueError):
            raise ProvisionError('provider_request_failed') from None
    def find(self, name):
        matches, cursor, seen = [], None, set()
        for _ in range(20):
            page = self.request('GET', '/list', params={'limit': 50, **({'cursor': cursor} if cursor else {})})
            rows = page.get('data')
            if not isinstance(rows, list) or len(rows) > 50:
                raise ProvisionError('provider_response_invalid')
            matches.extend(row for row in rows if isinstance(row, dict) and row.get('name') == name)
            cursor = page.get('next_cursor')
            if not cursor:
                return matches
            if not isinstance(cursor, str) or len(cursor) > 512 or cursor in seen:
                raise ProvisionError('provider_pagination_invalid')
            seen.add(cursor)
        raise ProvisionError('provider_pagination_limit')


def install(root, org, key, admin_key):
    if not KEY.fullmatch(key) or key == admin_key:
        raise ProvisionError('project_key_invalid')
    # Directory descriptor pins the destination; replacement cannot follow an env symlink.
    config = root / 'config'
    directory = os.open(config, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    temporary = '.composio-' + uuid.uuid4().hex
    try:
        binding_fd = os.open('integration.json', os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
        try:
            binding = json.loads(os.read(binding_fd, 65536))
            if binding.get('organization_id') != org:
                raise ProvisionError('tenant_identity_mismatch')
        finally:
            os.close(binding_fd)
        fd = os.open('runtime.env', os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
        try:
            original = os.fstat(fd)
            if not stat.S_ISREG(original.st_mode):
                raise ProvisionError('invalid_runtime_env')
            raw = os.read(fd, 1024 * 1024 + 1).decode()
            if len(raw) > 1024 * 1024:
                raise ProvisionError('invalid_runtime_env')
        finally:
            os.close(fd)
        if admin_key in raw:
            raise ProvisionError('admin_key_in_runtime_rejected')
        lines = raw.splitlines()
        selected = [line for line in lines if line.startswith('DOERS_COMPOSIO_API_KEY=')]
        if len(selected) > 1 or (selected and selected[0].split('=', 1)[1] not in ('', key)):
            raise ProvisionError('existing_project_key_conflict')
        if any('x-org-api-key' in line.lower() or line.startswith('DOERS_COMPOSIO_ORG_') for line in lines):
            raise ProvisionError('admin_key_in_runtime_rejected')
        content = '\n'.join(line for line in lines if not line.startswith('DOERS_COMPOSIO_API_KEY='))
        content += '\nDOERS_COMPOSIO_API_KEY=' + key + '\n'
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        try:
            os.fchown(fd, original.st_uid, original.st_gid)
            with os.fdopen(fd, 'w') as out:
                out.write(content)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temporary, 'runtime.env', src_dir_fd=directory, dst_dir_fd=directory)
            os.fsync(directory)
        finally:
            try: os.unlink(temporary, dir_fd=directory)
            except FileNotFoundError: pass
    finally:
        os.close(directory)


def provision(org, root, admin_dir, org_key_file=None, *, apply=False, transport=None):
    root = validate(org, root)
    name = 'doers_' + org.replace('-', '')
    result = {'organization_id': org, 'project_name': name, 'state': 'pending', 'restart_required': True}
    if not apply:
        return dict(result, mode='dry_run', reason='explicit_apply_required')
    admin_dir = safe_path(admin_dir)
    key_path = safe_path(org_key_file)
    if root == admin_dir or root in admin_dir.parents or root == key_path or root in key_path.parents:
        raise ProvisionError('admin_material_must_be_outside_tenant')
    info = admin_dir.stat()
    if not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700 or info.st_uid != os.geteuid():
        raise ProvisionError('private_admin_directory_required')
    admin_key = read_file(key_path, private=True).strip()
    if not KEY.fullmatch(admin_key):
        raise ProvisionError('invalid_org_key')
    lock = private_file(admin_dir / (org + '.lock'))
    db, api = None, None
    try:
        try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError: raise ProvisionError('provisioning_in_progress') from None
        ledger = admin_dir / 'composio.sqlite'
        os.close(private_file(ledger))
        db = sqlite3.connect(ledger, timeout=1, isolation_level=None)
        db.execute('CREATE TABLE IF NOT EXISTS projects(org TEXT PRIMARY KEY, root TEXT UNIQUE, name TEXT UNIQUE, state TEXT, project TEXT UNIQUE, key TEXT)')
        row = db.execute('SELECT root,name,state,project,key FROM projects WHERE org=?', (org,)).fetchone()
        if row and (row[0], row[1]) != (str(root), name):
            raise ProvisionError('ledger_identity_conflict')
        if not row:
            existing = read_file(root / 'config/runtime.env').splitlines()
            if any(line.startswith('DOERS_COMPOSIO_API_KEY=') and line.split('=', 1)[1] for line in existing):
                raise ProvisionError('existing_project_key_conflict')
        api = API(admin_key, transport)
        project, project_key = (row[3], row[4]) if row else (None, None)
        if not project:
            found = api.find(name)
            if len(found) > 1 or (found and not row):
                raise ProvisionError('existing_project_requires_manual_review')
            if found:
                project = found[0].get('id')
            elif row:
                return dict(result, reason='unknown_creation_outcome')
            else:
                # Commit intent before POST: never automatically repeat an uncertain mutation.
                db.execute('INSERT INTO projects VALUES(?,?,?,?,NULL,NULL)', (org, str(root), name, 'creating'))
                created = api.request('POST', '/new', json={'name': name, 'should_create_api_key': True})
                if created.get('name') != name:
                    raise ProvisionError('project_identity_mismatch')
                project, project_key = created.get('id'), created.get('api_key')
            if not isinstance(project, str) or not PROJECT.fullmatch(project):
                raise ProvisionError('project_identity_mismatch')
            if project_key is not None and (not isinstance(project_key, str) or not KEY.fullmatch(project_key) or project_key == admin_key):
                raise ProvisionError('project_key_invalid')
            db.execute('UPDATE projects SET project=?,key=?,state=? WHERE org=?', (project, project_key, 'pending', org))
        details = api.request('GET', '/' + project)
        if details.get('id') != project or details.get('name') != name or details.get('deleted') is not False:
            raise ProvisionError('project_identity_mismatch')
        if not project_key:
            keys = [item.get('key') for item in details.get('api_keys', []) if isinstance(item, dict)]
            keys = [key for key in keys if isinstance(key, str) and KEY.fullmatch(key) and key != admin_key]
            if len(keys) != 1:
                return dict(result, project_id=project, reason='project_key_requires_manual_recovery')
            project_key = keys[0]
            db.execute('UPDATE projects SET key=? WHERE org=?', (project_key, org))
        install(root, org, project_key, admin_key)
        db.execute("UPDATE projects SET state='ready' WHERE org=?", (org,))
        return dict(result, state='ready', project_id=project)
    finally:
        if api: api.client.close()
        if db: db.close()
        os.close(lock)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--organization-id', required=True)
    parser.add_argument('--tenant-root', required=True)
    parser.add_argument('--admin-dir', default='/srv/doers/provisioner')
    parser.add_argument('--org-key-file')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    try:
        if args.apply and (os.geteuid() != 0 or not args.org_key_file):
            raise ProvisionError('apply_requires_root_and_org_key_file')
        result = provision(args.organization_id, args.tenant_root, args.admin_dir, args.org_key_file, apply=args.apply)
        print(json.dumps(result))
        return 0 if result['state'] == 'ready' else 2
    except (ProvisionError, OSError, ValueError, KeyError, sqlite3.Error):
        # No exception repr: provider bodies, env values and keys must never reach logs.
        print(json.dumps({'state': 'pending', 'reason': 'provisioning_failed_inspect_private_state'}))
        return 2

if __name__ == '__main__':
    raise SystemExit(main())
