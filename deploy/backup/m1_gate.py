"""Forced command M1 v1: compare administrative records, never open sources."""
from contextlib import ExitStack
import errno
import grp
import os
from pathlib import Path
import pwd
import re
import stat
import sys
from uuid import UUID

ANCHOR = Path('/')
POLICY = Path('/etc/doers-m1')
OWNER = 0
ACCOUNT = 'doers-m1'
# Same generated ID grammar as backend/agent_profiles.py; catalog pins the exact ID.
ROLE_PATTERNS = (b'root-no-profiles', rb'profiles/agent-[a-f0-9]{16}', b'control', b'office', b'provider')
DENIED = (1, 'denied')


def identity_ok():
    account = pwd.getpwnam(ACCOUNT)
    return (account.pw_uid == os.getuid() == os.geteuid() != 0
            and account.pw_gid == grp.getgrnam(ACCOUNT).gr_gid == os.getgid() == os.getegid() != 0
            and set(os.getgroups()) <= {account.pw_gid})


def valid_record(data):
    header, *rows = data.split(b'\n')
    if len(rows) != len(ROLE_PATTERNS) + 1 or rows.pop() != b'':
        return False
    version, org, binding = header.split(b' ')
    if version != b'm1-v1' or org == binding:
        return False
    for raw in (org, binding):
        uid = UUID(raw.decode('ascii'))
        if not uid.int or str(uid).encode() != raw:
            return False
    proofs = set()
    for pattern, row in zip(ROLE_PATTERNS, rows, strict=True):
        match = re.fullmatch(pattern + rb' exclusive ([0-9a-f]{64})', row)
        if not match:
            return False
        proofs.add(match[1])
    return len(proofs) == len(ROLE_PATTERNS)


def require_private(fd, info, directory):
    # identity_ok already bound the effective GID to the named primary group.
    if info.st_gid != os.getegid() or stat.S_IMODE(info.st_mode) != (0o750 if directory else 0o640):
        raise PermissionError
    if sys.platform != 'linux' or not hasattr(os, 'getxattr'):
        raise PermissionError
    # Mode bits can describe an ACL mask rather than the owning group's rights.
    for kind in ('access', 'default') if directory else ('access',):
        try:
            os.getxattr(fd, 'system.posix_acl_' + kind)
        except OSError as exc:
            if exc.errno != errno.ENODATA:
                raise
        else:
            raise PermissionError


def approved():
    with ExitStack() as stack:
        def checked(name, parent=None, *, directory=False, ancestor=False):
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY
            fd = os.open(name, flags | (os.O_DIRECTORY if directory else 0), dir_fd=parent)
            stack.callback(os.close, fd)
            info = os.fstat(fd)
            if info.st_uid != OWNER or info.st_mode & 0o022:
                raise PermissionError
            if not directory and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                                  or not 0 < info.st_size <= 1024):
                raise PermissionError
            if not ancestor:
                require_private(fd, info, directory)
            return fd

        parent = checked(ANCHOR, directory=True, ancestor=True)
        *ancestors, private = POLICY.relative_to(ANCHOR).parts
        for part in ancestors:
            parent = checked(part, parent, directory=True, ancestor=True)
        parent = checked(private, parent, directory=True)
        catalog = os.read(checked('catalog', parent), 1025)
        grant = os.read(checked('grant', parent), 1025)
        return catalog == grant and valid_record(catalog)


def dispatch(args, env):
    try:
        if (not args and env.get('SSH_ORIGINAL_COMMAND') == 'm1-status'
                and not {'SSH_TTY', 'SSH_AUTH_SOCK', 'DISPLAY'}.intersection(env)
                and identity_ok() and approved()):
            return 0, 'm1-v1 policy-only data-disabled'
    except (OSError, KeyError, ValueError):
        pass
    return DENIED


if __name__ == '__main__':
    code, message = dispatch(sys.argv[1:], os.environ)
    print(message)
    sys.exit(code)
