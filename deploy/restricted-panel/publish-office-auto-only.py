#!/usr/bin/python3
"""Administrator approval: replace one pinned public JS asset, reusing the existing bounded publisher."""
import ast
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import types
import zlib

WORKER = Path('/usr/local/libexec/doers-panel-publisher.py')
OLD_SHA256 = '6196ce61dbe4ab7ce7a8cce0fe6ae8bd09c5448c85b1d981c2c713a75843bba6'
NEW_SHA256 = '4ce5b73691f397b23aadbdd4bef5ae30b90e253839b1e4d0f19d8951f33a5c4e'
COMMIT = '07e379468f81a043bcc4d8f4cfe865878e8d2547'
ASSET = 'dist/office-time-controls.js'
CONTENT_BASE64 = 'aW1wb3J0IHsgY3JlYXRlT2ZmaWNlVGltZUNvbnRyb2xsZXIgfSBmcm9tICcuL29mZmljZS10aW1lLWNvbnRyb2xsZXIuanMnOwoKLyoqIEF1dG9tYXRpYyBzY2VuZSBsaWdodGluZyBvbmx5LiBUaGUgbGVnYWN5IG1vdW50IG5hbWUgcHJlc2VydmVzIHRoZSBPZmZpY2UgQVBJLiAqLwpleHBvcnQgZnVuY3Rpb24gbW91bnRPZmZpY2VUaW1lQ29udHJvbHMoX3N1cmZhY2UsIHtvbkNoYW5nZSA9ICgpID0+IHt9fSA9IHt9KSB7CiAgLy8gTm8gRE9NIGFuZCBubyBsb2NhbFN0b3JhZ2U6IHByZXZpb3VzIGRheS9uaWdodC9wcmV2aWV3IGNob2ljZXMgY2Fubm90IHBpbiB0aGUgc2NlbmUuCiAgY29uc3QgY2xvY2sgPSBjcmVhdGVPZmZpY2VUaW1lQ29udHJvbGxlcih7b25DaGFuZ2V9KTsKICByZXR1cm4gewogICAgc25hcHNob3Q6IGNsb2NrLnNuYXBzaG90LAogICAgc2V0QXZhaWxhYmxlKCkge30sCiAgICBkZXN0cm95OiBjbG9jay5kZXN0cm95LAogIH07Cn0K'


def load(source):
    module = types.ModuleType('approved_doers_publisher')
    module.__file__ = str(WORKER)
    exec(compile(source, str(WORKER), 'exec'), module.__dict__)
    return module


def build_worker(source):
    if hashlib.sha256(source).hexdigest() != OLD_SHA256:
        raise RuntimeError('Original publisher identity changed; stop')
    old = load(source)
    blob = base64.b64decode(CONTENT_BASE64, validate=True)
    payload = {ASSET: {'sha256': hashlib.sha256(blob).hexdigest(),
                       'zlib_base64': base64.b64encode(zlib.compress(blob, 9)).decode()}}
    updates = {
        'BASE_RELEASE': "PLATFORM / 'releases/20261114-office-brasilia-796d413'",
        'NEW_RELEASE': "PLATFORM / 'releases/20261114-office-auto-only-07e3794'",
        'BASE_IMAGE': repr('doers-platform:20261114-office-brasilia-796d413'),
        'BASE_IMAGE_ID': repr('sha256:44fcc1f6e1fa496bb7f36cd17afcede40729f0150d8ac4ae3d37f7cb69a98fbb'),
        'NEW_IMAGE': repr('doers-platform:20261114-office-auto-only-07e3794'),
        'COMMIT': repr(COMMIT),
        'BASE_HASHES': repr({name: item['sha256'] for name, item in old.PAYLOAD.items()}),
        'FILES': repr((ASSET,)),
        'PAYLOAD': repr(payload),
    }
    tree = ast.parse(source)
    lines = source.decode().splitlines(keepends=True)
    replacements = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in updates:
                replacements.append((node.lineno-1, node.end_lineno, name+' = '+updates[name]+'\n'))
    if len(replacements) != len(updates):
        raise RuntimeError('Publisher format changed; no partial approval')
    for start, end, replacement in sorted(replacements, reverse=True):
        lines[start:end] = [replacement]
    result = ''.join(lines).encode()
    compile(result, str(WORKER), 'exec')
    return result


def main():
    if os.geteuid() != 0:
        raise PermissionError('This one-version approval must be run by the VPS administrator')
    source = WORKER.read_bytes()
    digest = hashlib.sha256(source).hexdigest()
    if digest == NEW_SHA256:
        active = load(source)
        state = json.loads(active.STATUS.read_text())
        if state.get('state') != 'deployed' or state.get('release_commit') != COMMIT:
            raise RuntimeError('Approval already installed but publication not confirmed; inspect state, do not repeat')
        active.verify_deployed_identity()
        active.wait_healthy()
        active.verify_public(active.approved_payload())
        print('AUTOMATIC_PUBLISHED — already verified; no duplicate deployment')
        return
    approved = build_worker(source)
    if hashlib.sha256(approved).hexdigest() != NEW_SHA256:
        raise RuntimeError('New approval checksum mismatch')
    old, new = load(source), load(approved)
    for path, directory in ((WORKER,False),(old.STATE,True),(old.PRIVATE,True)):
        old.trusted(path, directory=directory)
    with open(old.PRIVATE / 'lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads(old.STATUS.read_text())
        if state.get('state') != 'deployed' or state.get('release_commit') != old.COMMIT:
            raise RuntimeError('Previous deployment is not confirmed; stop')
        if any(old.REQUESTS.iterdir()):
            raise RuntimeError('Pending request; no overlapping operation')
        new.check_base()
        code_backup = old.PRIVATE / 'worker-before-auto-only.py'
        compose_backup = old.PRIVATE / 'compose-before-auto-only.yml'
        build_backup = old.PRIVATE / 'build-before-auto-only'
        if code_backup.exists() or compose_backup.exists() or build_backup.exists() or build_backup.is_symlink():
            raise RuntimeError('Prior approval artifacts exist; inspect rather than repeat')
        current_compose = new.COMPOSE.read_bytes()
        prior_backup = old.original_compose()
        new.new_compose(current_compose)
        paused = False
        try:
            old.run(['/usr/bin/systemctl','stop',old.UNIT+'.path'])
            paused = True
            worker_state = old.run(['/usr/bin/systemctl','show',old.UNIT+'.service','-p','ActiveState','--value'])
            if worker_state not in ('inactive','failed'):
                raise RuntimeError('Publisher service is busy; nothing is being stopped or overwritten')
            if WORKER.read_bytes() != source or new.COMPOSE.read_bytes() != current_compose:
                raise RuntimeError('Administrative state changed during approval; stop')
            old.atomic(code_backup, source, 0o600)
            old.atomic(compose_backup, prior_backup, 0o600)
            # Never carry the previous seven-asset build context into a one-asset approval.
            build = old.PRIVATE / 'build'
            if build.exists() or build.is_symlink():
                build.rename(build_backup)
            old.atomic(old.PRIVATE / 'compose.before.yml', current_compose, 0o600)
            old.atomic(WORKER, approved, 0o755)
            new.write_status(state='running',action='deploy')
            try:
                result = new.deploy()
                new.write_status(action='deploy',**result)
            except Exception as e:
                new.write_status(state='failed',action='deploy',error=type(e).__name__+': '+str(e)[:900])
                raise
        finally:
            if paused:
                old.run(['/usr/bin/systemctl','start',old.UNIT+'.path'])
    print('AUTOMATIC_PUBLISHED — lighting panel removed; automatic Brasília; agents not restarted')


if __name__ == '__main__':
    main()
