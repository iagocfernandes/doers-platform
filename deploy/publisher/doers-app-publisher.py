#!/usr/bin/python3
"""Doers app-only publisher. Administrator installs once; no shell or Docker access is granted to the agent.

The agent may replace/add dist assets and backend Python files, using the installed dependencies.
Infrastructure, dependency changes, host daemons, config, data and deletions are outside this grant.
"""
import ast
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

PLATFORM = Path('/srv/doers/platform')
APP = PLATFORM / 'app'
RELEASES = PLATFORM / 'releases'
COMPOSE = PLATFORM / 'compose.yml'
STATE = PLATFORM / 'app-publisher'
PRIVATE = STATE / 'private'
INBOX = STATE / 'requests'
STATUS = STATE / 'status.json'
CODE = Path('/usr/local/libexec/doers-app-publisher.py')
UNIT = 'doers-app-publisher'
OLD_UNIT = 'doers-panel-publisher'
OLD_PRIVATE = PLATFORM / 'panel-publisher/private'
ORIGIN = 'https://doers.srv1954243.hstgr.cloud'
UID, GID = 999, 987
MAX_REQUEST = 40 * 1024 * 1024
MAX_BLOB = 12 * 1024 * 1024
MAX_TOTAL = 28 * 1024 * 1024
MAX_FILES = 250
PROTECTED = ('doers-office.service', 'doers-control.service', 'doers-provider-joao.service', 'steve-gateway.service')
SUFFIXES = {'.js', '.mjs', '.css', '.html', '.json', '.svg', '.png', '.jpg', '.jpeg', '.webp', '.gif', '.avif', '.ico', '.woff', '.woff2', '.ttf', '.otf', '.map', '.txt', '.glb', '.gltf', '.bin', '.wasm', '.mp3', '.wav', '.m4a', '.webm', '.mp4'}
HEX = re.compile(r'[0-9a-f]{64}\Z')
IMAGE_ID = re.compile(r'sha256:[0-9a-f]{64}\Z')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def reject(message):
    raise RuntimeError(message)


def trusted(path, directory=False):
    s = Path(path).lstat()
    kind = stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode)
    if not kind or s.st_uid != 0 or s.st_mode & 0o022:
        reject('Untrusted administrative path: ' + str(path))


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic(path, data, mode=0o644):
    path = Path(path)
    temp = path.with_name('.' + path.name + '.' + uuid.uuid4().hex)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(temp, mode)
        os.replace(temp, path)
        sync_dir(path.parent)
    finally:
        if temp.exists():
            temp.unlink()


def save(path, value, private=False):
    atomic(path, json.dumps(value, indent=2, sort_keys=True).encode(), 0o600 if private else 0o644)


def load(path):
    trusted(path)
    return json.loads(Path(path).read_text())


def run(args, timeout=90):
    env = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'HOME': '/nonexistent', 'LANG': 'C.UTF-8', 'DOCKER_CONFIG': str(PRIVATE / 'docker-config')}
    result = subprocess.run(args, env=env, capture_output=True, text=True, timeout=timeout, cwd='/')
    if result.returncode:
        # Do not leak Docker/compose configuration or application logs to the public status file.
        reject('Administrative command failed: ' + Path(args[0]).name + ' ' + str(args[1:3]))
    return result.stdout.strip()


def docker(*args, timeout=90):
    return run(['/usr/bin/docker', '-H', 'unix:///var/run/docker.sock', *args], timeout)


def container():
    return json.loads(docker('inspect', 'doers-platform'))[0]


def protected_snapshot():
    return {s: run(['/usr/bin/systemctl', 'show', s, '-p', 'MainPID', '-p', 'NRestarts', '-p', 'ActiveState']) for s in PROTECTED}


def replace_image(data, old, new):
    pattern = r'(?m)^(\s+image:\s*)([\'\"]?)' + re.escape(old) + r'\2[ \t]*$'
    text, count = re.subn(pattern, lambda m: m[1] + new, data.decode())
    if count != 1:
        reject('Expected exactly one pinned panel image line')
    return text.encode()


def safe_relative(name):
    if not isinstance(name, str) or len(name) > 220:
        reject('Invalid path')
    parts = name.split('/')
    if not 2 <= len(parts) <= 10 or any(not re.fullmatch(r'[A-Za-z0-9_@][A-Za-z0-9_.@-]*', p) or p in ('.', '..') for p in parts):
        reject('Unsafe path')
    p = PurePosixPath(name)
    if parts[0] == 'dist' and p.suffix.lower() in SUFFIXES:
        return name
    if parts[0] == 'backend' and p.suffix == '.py':
        return name
    reject('Only public dist assets and backend Python source may be changed')


def unique_keys(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            reject('Duplicate JSON key')
        value[key] = item
    return value


def decode_request(raw):
    if len(raw) > MAX_REQUEST:
        reject('Request exceeds size limit')
    obj = json.loads(raw, object_pairs_hook=unique_keys)
    if not isinstance(obj, dict) or obj.get('action') not in ('deploy', 'rollback'):
        reject('Invalid action')
    if not isinstance(obj.get('base_release'), str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,120}', obj['base_release']):
        reject('Invalid base release')
    if not isinstance(obj.get('base_image_id'), str) or not IMAGE_ID.fullmatch(obj['base_image_id']):
        reject('Invalid base image identity')
    if obj['action'] == 'rollback':
        if set(obj) != {'action', 'base_release', 'base_image_id'}:
            reject('Rollback takes no payload')
        return obj, []
    if set(obj) != {'action', 'base_release', 'base_image_id', 'files'}:
        reject('Unexpected deploy fields')
    files = obj.get('files')
    if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
        reject('Invalid file count')
    decoded, seen, total = [], set(), 0
    for item in files:
        if not isinstance(item, dict) or set(item) != {'path', 'before', 'sha256', 'base64'}:
            reject('Invalid file record')
        name = safe_relative(item['path'])
        if name in seen:
            reject('Duplicate path')
        seen.add(name)
        before = item['before']
        if before is not None and (not isinstance(before, str) or not HEX.fullmatch(before)):
            reject('Invalid previous checksum')
        want = item['sha256']
        if not isinstance(want, str) or not HEX.fullmatch(want) or not isinstance(item['base64'], str):
            reject('Invalid content encoding')
        if len(item['base64']) > 4 * ((MAX_BLOB + 2) // 3):
            reject('File exceeds size limit')
        blob = base64.b64decode(item['base64'], validate=True)
        total += len(blob)
        if len(blob) > MAX_BLOB or total > MAX_TOTAL or sha(blob) != want:
            reject('Content size or checksum rejected')
        if name.startswith('backend/'):
            if len(blob) > 2 * 1024 * 1024:
                reject('Python source too large')
            ast.parse(blob, filename=name)  # parse only; never import or execute application code as root
        decoded.append((name, before, blob))
    for name in seen:
        if any(str(parent) in seen for parent in PurePosixPath(name).parents):
            reject('File/directory collision in payload')
    return obj, decoded


def source_tree(root):
    trusted(root, directory=True)
    for path in root.rglob('*'):
        if path.is_symlink():
            reject('Symlinks are not allowed in release source')
        s = path.lstat()
        if s.st_nlink != 1 and stat.S_ISREG(s.st_mode):
            reject('Hard-linked source rejected')
        trusted(path, directory=stat.S_ISDIR(s.st_mode))


def validate_base_files(root, files):
    for name, before, blob in files:
        target = root / name
        for parent in target.parents:
            if parent == root:
                break
            if parent.exists():
                trusted(parent, directory=True)
        if target.exists() or target.is_symlink():
            trusted(target)
            if before is None or sha(target.read_bytes()) != before:
                reject('Stale file: ' + name)
        elif before is not None:
            reject('Missing base file: ' + name)


def current_state():
    expected = load(PRIVATE / 'current.json')
    trusted(COMPOSE)
    trusted(RELEASES, directory=True)
    link = APP.lstat()
    release = Path(expected['release'])
    if release.parent != RELEASES or not APP.is_symlink() or link.st_uid != 0 or APP.resolve() != release:
        reject('Live app pointer differs from the recorded release')
    trusted(release, directory=True)
    if COMPOSE.read_bytes() != base64.b64decode(expected['compose'], validate=True):
        reject('Compose changed outside the publisher; administrator review required')
    live = container()
    if live['Image'] != expected['image_id'] or live['Config']['Image'] != expected['image']:
        reject('Live container identity differs from the recorded image')
    return expected


def swap_app(release):
    target = Path(release)
    if target.parent != RELEASES:
        reject('Invalid release pointer')
    trusted(target, directory=True)
    temp = PLATFORM / ('.app-publisher-' + uuid.uuid4().hex)
    temp.symlink_to(target)
    os.replace(temp, APP)
    sync_dir(PLATFORM)


def wait_healthy():
    deadline = time.monotonic() + 115
    while time.monotonic() < deadline:
        state = container()['State']
        health = state.get('Health', {}).get('Status')
        if state.get('Running') and health == 'healthy':
            return
        if state.get('Status') in ('exited', 'dead') or health == 'unhealthy':
            reject('Panel failed its existing healthcheck')
        time.sleep(2)
    reject('Panel healthcheck timed out')


def fetch(path, limit=MAX_BLOB + 1):
    req = urllib.request.Request(ORIGIN + path, headers={'Cache-Control': 'no-cache', 'X-Doers-Client': 'panel'})
    with urllib.request.urlopen(req, timeout=20) as response:
        return response.read(limit)


def verify_public(files):
    health = json.loads(fetch('/api/health', 65536))
    if health.get('service') != 'doers-panel' or health.get('mode') == 'local-read-only':
        reject('Public health response rejected')
    try:
        fetch('/api/agents', 65536)
    except urllib.error.HTTPError as e:
        if e.code != 401:
            reject('Unauthenticated API must return 401')
    else:
        reject('Unauthenticated API unexpectedly accessible')
    for name, before, blob in files:
        if name.startswith('dist/'):
            url = '/' + urllib.parse.quote(name[5:], safe='/@.-_')
            if sha(fetch(url)) != sha(blob):
                reject('Public asset mismatch: ' + name)


def compose_up():
    docker('compose', '-f', str(COMPOSE), 'up', '-d', '--no-deps', '--force-recreate', 'panel', timeout=120)


def status(state, current=None, **extra):
    record = {'state': state, 'scope': 'app-source-only; existing dependencies and infrastructure', **extra}
    if current:
        record.update({k: current[k] for k in ('release', 'image', 'image_id')})
    save(STATUS, record)


def apply_state(state):
    atomic(COMPOSE, base64.b64decode(state['compose'], validate=True), 0o600)
    compose_up()
    wait_healthy()
    if container()['Image'] != state['image_id']:
        reject('Container image readback failed')
    swap_app(state['release'])


def finish_journal():
    journal = PRIVATE / 'transaction.json'
    if journal.exists():
        journal.unlink()
        sync_dir(PRIVATE)


def recover_if_needed():
    journal = PRIVATE / 'transaction.json'
    if not journal.exists():
        return False
    tx = load(journal)
    # An incomplete rollout is always restored to the last good version, never guessed successful.
    apply_state(tx['before'])
    verify_public([])
    save(PRIVATE / 'current.json', tx['before'], private=True)
    if tx.get('previous_before') is not None:
        save(PRIVATE / 'previous.json', tx['previous_before'], private=True)
    elif (PRIVATE / 'previous.json').exists():
        (PRIVATE / 'previous.json').unlink()
    status('recovered', tx['before'], request_sha256=tx['request_sha256'])
    finish_journal()
    return True


def build_image(before, release, token):
    image_info = json.loads(docker('image', 'inspect', before['image_id']))[0]
    if image_info.get('Config', {}).get('OnBuild'):
        reject('Base image ONBUILD instructions are not allowed')
    build = PRIVATE / ('build-' + token)
    build.mkdir(mode=0o700)
    shutil.copytree(release / 'backend', build / 'backend')
    shutil.copytree(release / 'dist', build / 'dist')
    # BuildKit does not reliably accept a raw local image ID in FROM.
    # Create a root-controlled local reference and verify its immutable identity.
    base_tag = 'doers-platform:publisher-base-' + before['image_id'][7:31]
    docker('tag', before['image_id'], base_tag)
    if docker('image', 'inspect', base_tag, '--format', '{{.Id}}') != before['image_id']:
        reject('Local base tag identity mismatch')
    recipe = 'FROM ' + base_tag + '\nCOPY backend/ /app/backend/\nCOPY dist/ /app/dist/\n'
    atomic(build / 'Dockerfile', recipe.encode(), 0o600)
    image = 'doers-platform:app-' + token
    docker('build', '--pull=false', '--network=none', '--file', str(build / 'Dockerfile'), '--tag', image, str(build), timeout=240)
    new_id = docker('image', 'inspect', image, '--format', '{{.Id}}')
    if not IMAGE_ID.fullmatch(new_id):
        reject('Invalid built image identity')
    return image, new_id


def execute_request(raw):
    request_id = sha(raw)
    obj, files = decode_request(raw)
    before = current_state()
    if obj['base_release'] != Path(before['release']).name or obj['base_image_id'] != before['image_id']:
        reject('Request was prepared for another release; rebuild it against current production')
    services = protected_snapshot()
    previous_before = load(PRIVATE / 'previous.json') if (PRIVATE / 'previous.json').exists() else None
    if obj['action'] == 'rollback':
        if previous_before is None:
            reject('No previous version is available')
        after = previous_before
    else:
        root = Path(before['release'])
        source_tree(root)
        validate_base_files(root, files)
        release = RELEASES / ('app-' + request_id[:24])
        if release.exists() or release.is_symlink():
            reject('Release already exists; inspect status, do not overwrite')

        if shutil.disk_usage(PLATFORM).free < 1024 * 1024 * 1024:
            reject('Less than 1 GiB free; deployment paused before creating a release')
        shutil.copytree(root, release)
        for name, _, blob in files:
            target = release / name
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
            atomic(target, blob)
        # Fixed COPY-only build. No submitted Dockerfile, shell, RUN, dependencies or network.
        image, new_id = build_image(before, release, request_id[:24])
        new_compose = replace_image(base64.b64decode(before['compose']), before['image'], image)
        after = {'release': str(release), 'image': image, 'image_id': new_id, 'compose': base64.b64encode(new_compose).decode()}
    # Validate again after staging/build; another administrator may have acted in the meantime.
    if current_state() != before:
        reject('Production changed during staging')
    tx = {'before': before, 'after': after, 'previous_before': previous_before, 'request_sha256': request_id}
    save(PRIVATE / 'transaction.json', tx, private=True)
    status('deploying' if obj['action'] == 'deploy' else 'rolling_back', before, request_sha256=request_id)
    try:
        apply_state(after)
        verify_public(files)
        if protected_snapshot() != services:
            reject('A protected resident service changed during rollout')
        save(PRIVATE / 'previous.json', before, private=True)
        save(PRIVATE / 'current.json', after, private=True)
        status('deployed' if obj['action'] == 'deploy' else 'rolled_back', after, request_sha256=request_id, public_assets_verified=sum(n.startswith('dist/') for n, _, _ in files))
        finish_journal()
    except BaseException:
        recover_if_needed()
        raise


def read_claimed(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        s = os.fstat(fd)
        # A submitter may still be unlinking its temporary hard link. Contents remain
        # untrusted data and are copied into root-owned storage before parsing.
        if not stat.S_ISREG(s.st_mode) or s.st_uid not in (0, UID) or s.st_size > MAX_REQUEST:
            reject('Invalid request file identity/type/size')
        with os.fdopen(fd, 'rb', closefd=False) as f:
            data = f.read(MAX_REQUEST + 1)
        if len(data) > MAX_REQUEST:
            reject('Request exceeds size limit')
        return data
    finally:
        os.close(fd)


def process():
    if os.geteuid() != 0:
        reject('Use the installed administrator-owned service; direct invocation is not authorized')
    for p in (PLATFORM, STATE, PRIVATE):
        trusted(p, directory=True)
    trusted(CODE)
    with open(PRIVATE / 'lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            if recover_if_needed():
                return
            claimed = PRIVATE / 'claimed.json'
            request = INBOX / 'submit.request'
            if not claimed.exists() and not claimed.is_symlink():
                try:
                    os.rename(request, claimed)
                    sync_dir(INBOX)
                    sync_dir(PRIVATE)
                except FileNotFoundError:
                    return
            raw = read_claimed(claimed)
            # Freeze the request in root-owned storage before parsing or using any content.
            atomic(PRIVATE / 'last-request.json', raw, 0o600)
            claimed.unlink()
            sync_dir(PRIVATE)
            execute_request(raw)
        except Exception as e:
            if (PRIVATE / 'transaction.json').exists():
                status('recovery_required', error=type(e).__name__)
            else:
                # Detailed diagnostics remain in the root-only journal, not public status.
                atomic(PRIVATE / 'last-error.txt', (type(e).__name__ + ': ' + str(e)).encode(), 0o600)
                prior = load(PRIVATE / 'current.json')
                status('request_failed', prior, error=type(e).__name__)
                claimed = PRIVATE / 'claimed.json'
                if claimed.exists() or claimed.is_symlink():
                    if claimed.is_dir() and not claimed.is_symlink():
                        reject('Directory request rejected; administrator must remove it')
                    claimed.unlink()
            raise


def install():
    if os.geteuid() != 0:
        reject('Run this installer once in the administrator/root terminal')
    for p in (Path('/srv'), Path('/srv/doers'), PLATFORM, RELEASES, Path('/usr/local'), Path('/usr/local/libexec')):
        trusted(p, directory=True)
    trusted(COMPOSE)
    config_dir = PLATFORM / 'config'
    if config_dir.exists():
        trusted(config_dir, directory=True)
    if (PLATFORM / '.env').exists() or (PLATFORM / '.env').is_symlink():
        trusted(PLATFORM / '.env')
    if STATE.exists() or STATE.is_symlink() or CODE.exists() or CODE.is_symlink():
        reject('Publisher already installed or partial installation exists; inspect instead of overwriting')
    for suffix in ('service', 'timer'):
        dest = Path('/etc/systemd/system') / (UNIT + '.' + suffix)
        if dest.exists() or dest.is_symlink():
            reject('Refusing to overwrite an existing systemd unit')
    if not APP.is_symlink() or APP.lstat().st_uid != 0 or APP.resolve().parent != RELEASES:
        reject('Unexpected app release pointer')
    release = APP.resolve()
    source_tree(release)
    config = COMPOSE.read_bytes()
    live = container()
    if not live.get('State', {}).get('Running') or live.get('State', {}).get('Health', {}).get('Status') != 'healthy':
        reject('Existing panel must be healthy before granting publication')
    host = live['HostConfig']
    user = live['Config'].get('User', '')
    if user not in ('999:987', '999', '10001', '10001:10001', 'panel') or host.get('Privileged') or not host.get('ReadonlyRootfs') or 'ALL' not in (host.get('CapDrop') or []):
        reject('Existing app container isolation differs from approved non-root configuration')
    if not any('no-new-privileges' in x for x in (host.get('SecurityOpt') or [])):
        reject('Container must retain no-new-privileges')
    if any(m.get('Source') == '/var/run/docker.sock' or m.get('Destination') == '/var/run/docker.sock' for m in live.get('Mounts', [])):
        reject('Docker socket must not be mounted in the app')
    image, image_id = live['Config']['Image'], live['Image']
    if not IMAGE_ID.fullmatch(image_id):
        reject('Unexpected current image identity')
    replace_image(config, image, 'doers-platform:installation-check')
    if docker('compose', '-f', str(COMPOSE), 'config', '--services').splitlines() != ['panel']:
        reject('Only the existing single panel service is supported')
    if json.loads(docker('image', 'inspect', image_id))[0].get('Config', {}).get('OnBuild'):
        reject('Base image ONBUILD instructions are not supported')
    # No app code is run by the installer. No container or resident service is restarted.
    before_services = protected_snapshot()
    STATE.mkdir(mode=0o755)
    PRIVATE.mkdir(mode=0o700)
    (PRIVATE / 'docker-config').mkdir(mode=0o700)
    # Keep submission closed until all installation checks have completed.
    INBOX.mkdir(mode=0o700)
    current = {'release': str(release), 'image': image, 'image_id': image_id, 'compose': base64.b64encode(config).decode()}
    save(PRIVATE / 'current.json', current, private=True)
    source = globals().get('__approved_source__')
    if source is None:
        source = Path(__file__).read_bytes()
    compile(source, str(CODE), 'exec')
    atomic(CODE, source, 0o755)
    service = '''[Unit]
Description=Doers bounded reusable app publisher
After=docker.service network-online.target
[Service]
Type=oneshot
User=root
Group=root
ExecStart=/usr/bin/python3 -I /usr/local/libexec/doers-app-publisher.py --process
WorkingDirectory=/
TimeoutStartSec=600
MemoryMax=256M
TasksMax=96
CPUQuota=100%
UMask=0027
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=/srv/doers/platform
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK
'''
    timer = '''[Unit]
Description=Process authorized Doers app releases and recover interrupted rollouts
[Timer]
OnBootSec=30s
OnUnitInactiveSec=10s
AccuracySec=1s
Unit=doers-app-publisher.service
[Install]
WantedBy=timers.target
'''
    for suffix, text in (('service', service), ('timer', timer)):
        atomic(Path('/etc/systemd/system') / (UNIT + '.' + suffix), text.encode())
    # Transfer ownership of app rollout from the version-pinned publisher, with its lock held.
    trusted(OLD_PRIVATE, directory=True)
    with open(OLD_PRIVATE / 'lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        was_enabled = run(['/usr/bin/systemctl', 'is-enabled', OLD_UNIT + '.path']) == 'enabled'
        run(['/usr/bin/systemctl', 'stop', OLD_UNIT + '.path'])
        try:
            if run(['/usr/bin/systemctl', 'show', OLD_UNIT + '.service', '-p', 'ActiveState', '--value']) not in ('inactive', 'failed'):
                reject('Old publisher is busy')
            if any((PLATFORM / 'panel-publisher/requests').iterdir()):
                reject('Old publisher has a pending request')
            if current_state() != current:
                reject('Production changed during installation')
            # Real no-deployment Docker build: no container is started or replaced.
            build_image(current, release, 'installation-' + uuid.uuid4().hex[:12])
            run(['/usr/bin/systemctl', 'daemon-reload'])
            run(['/usr/bin/systemctl', 'enable', '--now', UNIT + '.timer'])
            if run(['/usr/bin/systemctl', 'is-active', UNIT + '.timer']) != 'active' or run(['/usr/bin/systemctl', 'is-enabled', UNIT + '.timer']) != 'enabled':
                reject('Persistent publisher timer activation failed')
            # Real sandboxed service smoke test: no request, therefore no deployment.
            run(['/usr/bin/systemctl', 'start', UNIT + '.service'])
            if protected_snapshot() != before_services or current_state() != current:
                reject('Unexpected app/resident service change during installation')
            run(['/usr/bin/systemctl', 'disable', OLD_UNIT + '.path'])
            status('ready', current, installation='verified', deploy_executed=False)
            os.chown(INBOX, 0, GID)
            os.chmod(INBOX, 0o770)
            sync_dir(STATE)
        except BaseException:
            try:
                run(['/usr/bin/systemctl', 'disable', '--now', UNIT + '.timer'])
            finally:
                if was_enabled:
                    run(['/usr/bin/systemctl', 'enable', '--now', OLD_UNIT + '.path'])
                else:
                    run(['/usr/bin/systemctl', 'start', OLD_UNIT + '.path'])
            raise
    print('DEPLOY_CONTINUO_PRONTO — servico persistente verificado; nenhum deploy ou reinicio de agentes executado.')
    print('Escopo: codigo Python do app e arquivos publicos; dependencias, infraestrutura, exclusoes e servicos externos continuam administrativos.')


def client_status():
    obj = json.loads(STATUS.read_text())
    if obj.get('state') in ('deploying', 'rolling_back', 'recovery_required'):
        reject('Publisher is busy or recovering; inspect status before submitting')
    if APP.resolve() != Path(obj['release']):
        reject('Publisher status does not match the live source pointer')
    return obj


def prepare(source, names):
    current = client_status()
    root = Path(source).resolve(strict=True)
    files = []
    for name in names:
        safe_relative(name)
        path = root / name
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            reject('Source must be a regular file within the chosen project')
        blob = path.read_bytes()
        previous = APP / name
        before = sha(previous.read_bytes()) if previous.is_file() else None
        if before == sha(blob):
            continue
        files.append({'path': name, 'before': before, 'sha256': sha(blob), 'base64': base64.b64encode(blob).decode()})
    obj = {'action': 'deploy', 'base_release': Path(current['release']).name, 'base_image_id': current['image_id'], 'files': files}
    raw = json.dumps(obj, sort_keys=True).encode()
    decode_request(raw)
    sys.stdout.write(raw.decode() + '\n')


def submit(raw):
    obj, _ = decode_request(raw)
    current = client_status()
    if obj['base_release'] != Path(current['release']).name or obj['base_image_id'] != current['image_id']:
        reject('Rebuild the request against the current release')
    # Link publishes a complete request atomically and fails if another request is pending.
    temp = INBOX / ('.upload-' + uuid.uuid4().hex)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.link(temp, INBOX / 'submit.request', follow_symlinks=False)
    finally:
        temp.unlink(missing_ok=True)
        sync_dir(INBOX)
    print(json.dumps({'state': 'queued_not_deployed', 'request_sha256': sha(raw)}))


if __name__ == '__main__':
    if sys.argv[1:] == ['--process']:
        process()
    elif sys.argv[1:] == ['--status']:
        print(STATUS.read_text())
    elif len(sys.argv) >= 4 and sys.argv[1] == '--prepare':
        prepare(sys.argv[2], sys.argv[3:])
    elif len(sys.argv) == 3 and sys.argv[1] == '--submit':
        with open(sys.argv[2], 'rb') as f:
            submit(f.read(MAX_REQUEST + 1))
    elif sys.argv[1:] == ['--rollback']:
        current = client_status()
        submit(json.dumps({'action': 'rollback', 'base_release': Path(current['release']).name, 'base_image_id': current['image_id']}, sort_keys=True).encode())
    elif not sys.argv[1:]:
        install()
    else:
        raise SystemExit('Modes: administrator install; --process; --status; --prepare SOURCE FILE...; --submit REQUEST.json; --rollback')
