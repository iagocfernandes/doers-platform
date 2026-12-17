#!/usr/bin/env python3
"""Prepare locally; publish only through a reviewed root-owned release approval.

This is a one-shot administrative procedure. It never installs/replaces a worker,
changes environment, provisions a volume, runs migrations or restarts agents.
"""
import argparse
import ast
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import time
import urllib.error
import urllib.request
from uuid import UUID

BASE = '8895a8001481171d326bc867465efd28c9ebe44c'
ROOT = Path('/srv/doers/platform')
APPROVAL = ROOT / 'config/assistant-release-approval.json'
COMPOSE = ROOT / 'compose.yml'
CANDIDATE = ROOT / 'config/assistant-compose.approved.yml'
ENV = ROOT / 'config/platform.env'
BINDINGS = ROOT / 'config/agent-bindings.json'
CANDIDATE_BINDINGS = ROOT / 'config/assistant-agent-bindings.approved.json'
PILOT_CONTROL = '/run/doers-assistant-pilot/control'
ORIGIN = 'https://doers.srv1954243.hstgr.cloud'
PRIVATE = ROOT / 'assistants'
WORKERS = {'app': Path('/usr/local/libexec/doers-app-publisher.py'),
           'panel': Path('/usr/local/libexec/doers-panel-publisher.py')}
PROTECTED = ('steve-gateway.service', 'doers-office.service', 'doers-control.service',
             'doers-provider-office.service', 'doers-provider-joao.service', 'doers-gustavo.service')
FIXED_DELTA = {'backend/app.py', 'backend/platform.py', 'dist/organization-settings.css', 'dist/index.html', 'dist/live.js', 'dist/integration-configurations.js',
               'dist/tenant-integrations.js', 'dist/assistant-consent.js', 'dist/organization-integrations.js',
               'scripts/rls-local-auth.sql', 'supabase/migrations/20261121061057_assistant_agent_directory.sql',
               'supabase/tests/assistant_agent_directory.sql', '.github/workflows/ci.yml',
               'package.json', 'deploy/assistant-release/README.md'}
PATTERNS = (r'backend/(?:test_)?assistant_[a-z_]+\.py', r'deploy/assistant-release/[a-z_.-]+',
            r'notes/assistant[a-z_-]*\.md', r'scripts/(?:check|smoke)-assistant[a-z_-]*\.(?:py|mjs)',
            r'tests/(?:assistant|organization-integrations)[a-z_.-]*\.mjs')


def need(value, reason):
    if not value:
        raise RuntimeError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(*args, cwd=None, timeout=90):
    result = subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    need(result.returncode == 0, 'command_failed:' + Path(args[0]).name)
    return result.stdout.decode().strip()


def git(repo, *args):
    return run('git', '-C', str(repo), *args)


def tree(repo, revision):
    result = {}
    for record in git(repo, 'ls-tree', '-rz', '--full-tree', revision).split('\0'):
        if not record:
            continue
        meta, name = record.split('\t', 1)
        mode, kind, blob = meta.split()
        need(mode in ('100644', '100755') and kind == 'blob', 'unsupported_git_entry')
        need(not Path(name).is_absolute() and '..' not in Path(name).parts, 'unsafe_git_path')
        need(not any(p in ('.env', 'auth.json', '.local') for p in Path(name).parts), 'private_path_in_git')
        result[name] = (mode, blob)
    return result


def prepare(repo, revision, output):
    need(re.fullmatch(r'[a-f0-9]{40}', revision), 'full_commit_required')
    need(git(repo, 'merge-base', BASE, revision) == BASE, 'approved_base_not_ancestor')
    before, after = tree(repo, BASE), tree(repo, revision)
    changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    need(changed, 'empty_release')
    need(all(p in FIXED_DELTA or any(re.fullmatch(pattern, p) for pattern in PATTERNS) for p in changed), 'unexpected_release_delta')
    need(all(p in after for p in changed), 'deletions_not_authorized')
    if 'backend/platform.py' in changed:
        old = ast.parse(git(repo, 'show', BASE + ':backend/platform.py'))
        new = ast.parse(git(repo, 'show', revision + ':backend/platform.py'))
        binding = next(node for node in new.body if isinstance(node, ast.ClassDef) and node.name == 'HermesBindings')
        methods = [node for node in binding.body if isinstance(node, ast.FunctionDef) and node.name == 'control_socket']
        need(len(methods) == 1, 'resident_module_change_not_additive')
        binding.body.remove(methods[0])
        need(ast.dump(old) == ast.dump(new), 'resident_module_change_not_additive')
    output.mkdir(mode=0o700)  # Never overwrite an existing package.
    source = output / 'source'
    source.mkdir(mode=0o700)
    manifest = {}
    for name, (mode, blob) in after.items():
        raw = subprocess.run(['git', '-C', str(repo), 'cat-file', 'blob', blob], check=True, stdout=subprocess.PIPE).stdout
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        path.chmod(int(mode[-3:], 8))
        manifest[name] = sha(raw)
    (source / 'SOURCE_COMMIT').write_text(revision + '\n')
    (source / 'publication-manifest.json').write_text(json.dumps({p: h for p, h in manifest.items() if p.startswith(('backend/', 'dist/', 'deploy/'))}, sort_keys=True, indent=2) + '\n')
    data = {'base_commit': BASE, 'commit': revision, 'delta': {p: manifest[p] for p in changed},
            'files': manifest, 'image_tag': 'doers-platform:assistants-' + revision[:12]}
    (output / 'manifest.json').write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')
    print(json.dumps({'prepared': revision, 'changed_files': len(changed), 'manifest_sha256': sha((output / 'manifest.json').read_bytes())}))


def regular(path, digest=None, *, private=False):
    for parent in path.parents:
        info = parent.lstat()
        need(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022, 'untrusted_parent')
    info = path.lstat()
    need(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022, 'untrusted_file')
    if private:
        need(not info.st_mode & 0o077, 'private_file_permissions')
    raw = path.read_bytes()
    if digest is not None:
        need(sha(raw) == digest, 'approved_file_changed')
    return raw


def atomic(path, raw, mode=0o600):
    target = path.with_name(path.name + '.assistant-new')
    previous_info = path.stat() if path.exists() else None
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, mode)
    try:
        with os.fdopen(fd, 'wb') as stream:
            if previous_info:
                os.fchown(stream.fileno(), previous_info.st_uid, previous_info.st_gid)
                os.fchmod(stream.fileno(), stat.S_IMODE(previous_info.st_mode))
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(target, path)
    finally:
        target.unlink(missing_ok=True)


def point(path):
    temporary = ROOT / '.assistant-app-new'
    temporary.symlink_to(path)
    try:
        os.replace(temporary, ROOT / 'app')
    finally:
        temporary.unlink(missing_ok=True)


def state(unit):
    return run('systemctl', 'show', unit, '-p', 'ActiveState', '-p', 'MainPID', '-p', 'NRestarts')


def image_id():
    return run('docker', 'inspect', '--format', '{{.Image}}', 'doers-platform')


def panel_up(expected):
    run('docker', 'compose', '-f', str(COMPOSE), 'up', '-d', '--no-deps', '--force-recreate', 'panel')
    for _ in range(60):
        value = run('docker', 'inspect', '--format', '{{.Image}} {{.State.Health.Status}}', 'doers-platform')
        if value == expected + ' healthy':
            return
        time.sleep(1)
    raise RuntimeError('panel_health_timeout')


def public_health(manifest):
    for name in ('dist/index.html', 'dist/organization-integrations.js', 'dist/assistant-consent.js'):
        url = ORIGIN + ('/' if name == 'dist/index.html' else '/' + name.removeprefix('dist/'))
        with urllib.request.urlopen(urllib.request.Request(url, headers={'Cache-Control': 'no-cache'}), timeout=8) as response:
            need(sha(response.read()) == manifest['files'][name], 'public_asset_mismatch')
    for suffix in ('/.well-known/oauth-protected-resource', '/.well-known/oauth-authorization-server'):
        with urllib.request.urlopen(ORIGIN + suffix, timeout=8) as response:
            data = json.load(response)
            need(data.get('resource', data.get('issuer')) in (ORIGIN, ORIGIN + '/mcp'), 'metadata_origin_mismatch')
    try:
        urllib.request.urlopen(ORIGIN + '/mcp', timeout=8)
    except urllib.error.HTTPError as error:
        need(error.code == 401 and 'resource_metadata=' in error.headers.get('WWW-Authenticate', ''), 'mcp_auth_boundary')
    else:
        raise RuntimeError('mcp_auth_missing')



def validate_candidate(existing, proposed, manifest, approval):
    """Only image, three assistant env fields and its one private mount may differ."""
    baseline, candidate = json.loads(json.dumps(existing)), json.loads(json.dumps(proposed))
    before, after = baseline['services']['panel'], candidate['services']['panel']
    need(after['image'] == manifest['image_tag'], 'unexpected_candidate_image')
    after['image'] = before['image']
    permitted = {'DOERS_ASSISTANT_PUBLIC_ORIGIN', 'DOERS_ASSISTANT_DB', 'DOERS_ASSISTANT_CONTAINER_BINDINGS'}
    for key in permitted:
        after.setdefault('environment', {}).pop(key, None)
        before.setdefault('environment', {}).pop(key, None)
    old_volumes = before.get('volumes', [])
    new_volumes = after.get('volumes', [])
    if approval.get('pilot_binding') is not None:
        pilot_mounts = [v for v in new_volumes if v.get('target') == PILOT_CONTROL]
        need(len(pilot_mounts) == 1 and pilot_mounts[0].get('type') == 'bind' and pilot_mounts[0].get('source') == PILOT_CONTROL and pilot_mounts[0].get('read_only') is True, 'invalid_pilot_socket_mount')
        need(not any(v.get('target') == PILOT_CONTROL for v in old_volumes), 'pilot_mount_already_exists')
        new_volumes = [v for v in new_volumes if v.get('target') != PILOT_CONTROL]
    after['volumes'] = [v for v in new_volumes if v.get('target') != '/var/lib/doers-assistants']
    before['volumes'] = [v for v in old_volumes if v.get('target') != '/var/lib/doers-assistants']
    need(baseline == candidate, 'candidate_exceeds_panel_only_scope')


def validate_pilot_bindings(previous, candidate, approval):
    before, after, pilot = json.loads(previous), json.loads(candidate), approval['pilot_binding']
    need(isinstance(pilot, dict) and set(pilot) == {'organization_id', 'agent_id', 'broker_socket'}, 'unexpected_pilot_binding_fields')
    need(all(str(UUID(pilot[key])) == pilot[key] for key in ('organization_id', 'agent_id')), 'invalid_pilot_identity')
    need(pilot['broker_socket'] == PILOT_CONTROL + '/broker.sock', 'invalid_pilot_broker')
    need(isinstance(before, list) and after == before + [pilot], 'bindings_change_not_append_only')
    need(not any((row.get('organization_id'), row.get('agent_id')) == (pilot['organization_id'], pilot['agent_id']) for row in before), 'pilot_binding_already_exists')
    enrollment = pilot['organization_id'] + '/' + pilot['agent_id'] + '=' + pilot['broker_socket']
    need(enrollment in approval['container_bindings'].split(','), 'pilot_not_enrolled')


def switch_panel(candidate, previous, approval, manifest, release, services, binding_change=None):
    try:
        if binding_change is not None:
            atomic(BINDINGS, binding_change[1])
        atomic(COMPOSE, candidate)
        # prepare proves resident modules unchanged except the additive binding getter.
        point(release / 'source')
        panel_up(approval['image_id'])
        public_health(manifest)
        need({unit: state(unit) for unit in PROTECTED} == services, 'protected_service_changed')
        atomic(release / 'PUBLISHED.json', json.dumps({'commit': approval['commit'], 'image_id': approval['image_id'],
               'scope': 'panel-only', 'source_release': str(release / 'source')}).encode())
    except BaseException:
        point(Path(approval['previous_release']))
        if binding_change is not None:
            atomic(BINDINGS, binding_change[0])
        atomic(COMPOSE, previous)
        panel_up(approval['previous_image_id'])
        atomic(release / 'ROLLED_BACK', b'previous panel restored; OAuth database preserved\n')
        raise


def apply_approved():
    need(os.geteuid() == 0, 'administrator_execution_required')
    approval = json.loads(regular(APPROVAL, private=True))
    locks = []
    for path in (ROOT / 'app-publisher/private/lock', ROOT / 'panel-publisher/private/lock', Path('/run/lock/doers-tenant-panel-publish.lock')):
        if not path.parent.exists():
            continue
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        stream = os.fdopen(fd, 'a')
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        locks.append(stream)
    commit = approval['commit']
    need(re.fullmatch(r'[a-f0-9]{40}', commit) and approval['base_commit'] == BASE, 'wrong_approved_base')
    release = ROOT / 'releases' / ('assistants-' + commit[:12])
    need(not release.is_symlink() and release.resolve() == release, 'unsafe_release')
    manifest = json.loads(regular(release / 'manifest.json', approval['manifest_sha256']))
    need(manifest['base_commit'] == BASE and manifest['commit'] == commit, 'wrong_manifest')
    need(regular(release / 'source/SOURCE_COMMIT').decode().strip() == commit, 'wrong_source_marker')
    runtime_manifest = json.loads(regular(release / 'source/publication-manifest.json'))
    need(runtime_manifest == {p: h for p, h in manifest['files'].items() if p.startswith(('backend/', 'dist/', 'deploy/'))}, 'wrong_publication_manifest')
    need(approval['ci_commit'] == commit and approval['ci_conclusion'] == 'success', 'ci_not_approved')
    need(approval['checks'] == {'sql': True, 'e2e': True, 'image': True, 'isolation': True}, 'missing_release_checks')
    for name, digest in manifest['files'].items():
        need(not Path(name).is_absolute() and '..' not in Path(name).parts, 'unsafe_manifest_path')
        path = release / 'source' / name
        need(path.resolve().is_relative_to(release / 'source'), 'unsafe_source')
        regular(path, digest)
    need(set(approval['publisher_sha256']) == {name for name, path in WORKERS.items() if path.exists()}, 'publisher_inventory_changed')
    for name, digest in approval['publisher_sha256'].items():
        regular(WORKERS[name], digest)
    regular(ENV, approval['env_sha256'], private=True)
    previous_bindings = regular(BINDINGS, approval['bindings_sha256'])
    binding_change = None
    if approval.get('pilot_binding') is not None:
        candidate_bindings = regular(CANDIDATE_BINDINGS, approval['candidate_bindings_sha256'], private=True)
        validate_pilot_bindings(previous_bindings, candidate_bindings, approval)
        need(Path(PILOT_CONTROL + '/broker.sock').is_socket(), 'pilot_socket_unavailable')
        binding_change = (previous_bindings, candidate_bindings)
    previous = regular(COMPOSE, approval['compose_sha256'])
    candidate = regular(CANDIDATE, approval['candidate_compose_sha256'], private=True)
    info = PRIVATE.lstat()
    need(stat.S_ISDIR(info.st_mode) and info.st_uid == 999 and info.st_gid == 987 and stat.S_IMODE(info.st_mode) == 0o700, 'private_volume_not_provisioned')
    old_release = Path(approval['previous_release'])
    need(old_release.resolve().is_relative_to(ROOT / 'releases') and old_release != release / 'source', 'invalid_rollback_release')
    need((ROOT / 'app').resolve() == old_release and image_id() == approval['previous_image_id'], 'live_baseline_changed')
    need((old_release / 'SOURCE_COMMIT').read_text().strip() == BASE, 'live_source_base_changed')
    need(run('docker', 'image', 'inspect', manifest['image_tag'], '--format', '{{.Id}} {{index .Config.Labels "org.opencontainers.image.revision"}}') == approval['image_id'] + ' ' + commit, 'staged_image_mismatch')
    # Candidate is reviewed infra, never derived from arbitrary runtime arguments.
    resolved = json.loads(run('docker', 'compose', '--project-directory', str(ROOT), '-f', str(CANDIDATE), 'config', '--format', 'json'))
    existing = json.loads(run('docker', 'compose', '--project-directory', str(ROOT), '-f', str(COMPOSE), 'config', '--format', 'json'))
    validate_candidate(existing, resolved, manifest, approval)
    panel = resolved['services']['panel']
    need(panel['image'] == manifest['image_tag'] and panel['user'] == '999:987' and panel.get('read_only') is True, 'candidate_panel_boundary')
    mounts = [v for v in panel.get('volumes', []) if v.get('target') == '/var/lib/doers-assistants']
    need(len(mounts) == 1 and mounts[0].get('source') == str(PRIVATE) and not mounts[0].get('read_only', False), 'candidate_private_volume')
    environment = panel.get('environment', {})
    need(environment.get('DOERS_ASSISTANT_PUBLIC_ORIGIN') == ORIGIN and environment.get('DOERS_ASSISTANT_DB') == '/var/lib/doers-assistants/connections.sqlite', 'candidate_assistant_environment')
    need(environment.get('DOERS_ASSISTANT_CONTAINER_BINDINGS') == approval['container_bindings'], 'candidate_container_enrollment')
    need(not any('/home' in str(v.get('target', '')) or 'docker.sock' in str(v) for v in panel.get('volumes', [])), 'candidate_private_home_or_docker_mount')
    for name in WORKERS:
        need('ActiveState=active' not in state('doers-' + name + '-publisher.service'), 'publisher_busy')
        need(not list((ROOT / (name + '-publisher/requests')).glob('*.request')), 'publisher_request_pending')
    services = {unit: state(unit) for unit in PROTECTED}
    need(all('ActiveState=active' in value for value in services.values()), 'protected_service_unavailable')
    backup = release / 'rollback'
    backup.mkdir(mode=0o700)
    atomic(backup / 'compose.yml', previous)
    if binding_change is not None:
        atomic(backup / 'agent-bindings.json', previous_bindings)
    def interrupted(*_):
        raise RuntimeError('publication_interrupted')
    handlers = {sig: signal.signal(sig, interrupted) for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
    try:
        switch_panel(candidate, previous, approval, manifest, release, services, binding_change)
    finally:
        for sig, handler in handlers.items():
            signal.signal(sig, handler)
        for stream in locks:
            stream.close()
    print('ASSISTANT_PANEL_PUBLISHED ' + commit)


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='command', required=True)
    local = commands.add_parser('prepare')
    local.add_argument('--repo', type=Path, default=Path.cwd())
    local.add_argument('--commit', required=True)
    local.add_argument('--output', type=Path, required=True)
    commands.add_parser('apply-approved')
    args = parser.parse_args()
    if args.command == 'prepare':
        prepare(args.repo, args.commit, args.output)
    else:
        apply_approved()


if __name__ == '__main__':
    main()
