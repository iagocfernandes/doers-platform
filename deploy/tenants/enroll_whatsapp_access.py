#!/usr/bin/env python3
"""Tenant operator enrollment; read-only unless --apply, no restart or pairing.

Stage only the managed-channel opt-in for an already built/verified image. Use
the protected config_reload operator separately. Never run bootstrap on a live
home. No credential, native access flag, persona, model or destination is copied.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import tempfile

if __package__:
    from .tenant_profile import add_tenant_argument, load_profile
else:
    from tenant_profile import add_tenant_argument, load_profile

FLAG = 'DOERS_WHATSAPP_ACCESS_MANAGED'


def check(path, uid, directory=False, private=True):
    for ancestor in (path, *path.parents):
        if ancestor.is_symlink(): raise ValueError('unsafe_enrollment_path')
    info = path.stat()
    if (not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)) or
            info.st_uid not in (0, uid) or stat.S_IMODE(info.st_mode) & (0o022 if directory or not private else 0o077)):
        raise ValueError('unsafe_enrollment_permissions')
    return info


def environment(raw):
    lines = raw.decode().splitlines(keepends=True)
    matches = [index for index, line in enumerate(lines) if line.startswith(FLAG + '=')]
    if len(matches) > 1: raise ValueError('ambiguous_enrollment_flag')
    if matches: lines[matches[0]] = FLAG + '=1\n'
    else:
        if lines and not lines[-1].endswith('\n'): lines[-1] += '\n'
        lines.append(FLAG + '=1\n')
    result = ''.join(lines).encode()
    # Compare all non-flag lines, allowing only a final newline before appending.
    remove = lambda value: b'\n'.join(line for line in value.splitlines() if not line.startswith((FLAG+'=').encode()))
    if remove(raw) != remove(result): raise ValueError('unexpected_environment_change')
    return result


def atomic(path, value, original, info):
    if path.read_bytes() != original: raise ValueError('concurrent_enrollment_change')
    fd, temporary = tempfile.mkstemp(prefix='.access-enroll-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(value); output.flush(); os.fsync(output.fileno())
        os.chown(temporary, info.st_uid, info.st_gid)
        os.chmod(temporary, stat.S_IMODE(info.st_mode))
        if path.read_bytes() != original: raise ValueError('concurrent_enrollment_change')
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    add_tenant_argument(parser)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--image-id', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    try:
        profile = load_profile(args.tenant)
    except ValueError as error:
        parser.error(str(error))
    if os.geteuid() != 0 or not re.fullmatch(r'[a-f0-9]{40}', args.commit) or not re.fullmatch(r'sha256:[a-f0-9]{64}', args.image_id):
        raise ValueError('explicit_root_image_identity_required')
    source = profile.root / 'releases' / args.commit
    manifest = json.loads((source/'source-manifest.json').read_text())
    if manifest.get('commit') != args.commit: raise ValueError('source_identity_mismatch')
    for name, digest in manifest['files'].items():
        relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts: raise ValueError('unsafe_source_manifest')
        file = source / name; check(file,profile.uid,private=False)
        if hashlib.sha256(file.read_bytes()).hexdigest() != digest: raise ValueError('source_hash_mismatch')
    image = profile.catalog_image(args.commit)
    actual = subprocess.check_output(['docker','image','inspect',image,'--format','{{.Id}}'],text=True).strip()
    if actual != args.image_id: raise ValueError('image_identity_mismatch')
    paths = [profile.root/'config/runtime.env', profile.root/'home/.env']
    info = [check(path,profile.uid) for path in paths]
    before = [path.read_bytes() for path in paths]
    after = [environment(value) for value in before]
    result = dict(source_commit=args.commit, image=image, read_only=not args.apply,
        managed_opt_in_staged=False, credentials_changed=False, native_access_flags_changed=False,
        persona_changed=False, notification_destinations_changed=False, gateway_restarted=False, messages_sent=0)
    if not args.apply:
        print(json.dumps(result,sort_keys=True)); return
    backup_root = profile.root/'private-updates'
    metadata = check(backup_root,profile.uid,directory=True)
    if metadata.st_uid != 0: raise ValueError('root_backup_parent_required')
    folder = backup_root/('whatsapp-access-enroll-' + secrets.token_hex(6))
    folder.mkdir(mode=0o700)
    for name,value in zip(('runtime.env','home.env'),before):
        file = folder/name; file.write_bytes(value); file.chmod(0o600)
    socket = profile.run_dir/'access'
    if not socket.exists(): socket.mkdir(mode=0o750); os.chown(socket,profile.uid,profile.gid)
    socket_info = check(socket,profile.uid,directory=True)
    if socket_info.st_uid != profile.uid or socket_info.st_gid != profile.gid or stat.S_IMODE(socket_info.st_mode) != 0o750:
        raise ValueError('unexpected_access_socket_directory')
    for path,value,old,metadata in zip(paths,after,before,info): atomic(path,value,old,metadata)
    result.update(managed_opt_in_staged=True, backup=str(folder))
    receipt=folder/'verification.json'; receipt.write_text(json.dumps(result,indent=2)+'\n'); receipt.chmod(0o600)
    print(json.dumps(result,sort_keys=True))


if __name__ == '__main__':
    try: main()
    except Exception as error:
        print(json.dumps(dict(success=False,error_type=type(error).__name__)))
        raise SystemExit(1)
