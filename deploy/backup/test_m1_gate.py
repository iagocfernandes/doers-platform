import errno
import grp
import os
import stat
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import m1_gate as gate


class GateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.policy = self.base / 'policy'
        self.policy.mkdir()
        self.policy.chmod(0o750)
        self.catalog = self.policy / 'catalog'
        self.grant = self.policy / 'grant'
        self.profile = b'profiles/agent-0123456789ab4def'
        self.record = (b'm1-v1 11111111-1111-4111-8111-111111111111 '
                       b'22222222-2222-4222-8222-222222222222\n' + b''.join(
                           role + b' exclusive ' + str(i).encode() * 64 + b'\n'
                           for i, role in enumerate((b'root-no-profiles', self.profile,
                                                     b'control', b'office', b'provider'), 1)))
        self.catalog.write_bytes(self.record)
        self.grant.write_bytes(self.record)
        self.catalog.chmod(0o640)
        self.grant.chmod(0o640)
        if sys.platform != 'linux':
            self.enterContext(patch.object(sys, 'platform', 'linux'))
            self.enterContext(patch.object(os, 'getxattr', create=True,
                                          side_effect=OSError(errno.ENODATA, 'absent')))
        self.env = {'SSH_ORIGINAL_COMMAND': 'm1-status'}

    def request(self, argv=()):
        with patch.object(gate, 'POLICY', self.policy), patch.object(gate, 'OWNER', os.getuid()), \
                patch.object(gate, 'identity_ok', return_value=True), \
                patch.object(gate, 'ANCHOR', self.base):
            return gate.dispatch(argv, self.env)

    def test_revoke_and_reauthorize(self):
        self.assertEqual(self.request(), (0, 'm1-v1 policy-only data-disabled'))
        self.grant.unlink()
        self.assertEqual(self.request(), (1, 'denied'))
        self.grant.write_bytes(self.record)
        self.grant.chmod(0o640)
        self.assertEqual(self.request()[0], 0)
        self.assertEqual(self.catalog.read_bytes(), self.record)

    def test_private_modes(self):
        for path, expected, public in ((self.policy, 0o750, 0o755),
                                       (self.catalog, 0o640, 0o644),
                                       (self.grant, 0o640, 0o644)):
            for mode in (public, expected & 0o700, expected | 0o4000):
                with self.subTest(path=path.name, mode=oct(mode)):
                    path.chmod(mode)
                    try:
                        self.assertEqual(self.request(), gate.DENIED)
                    finally:
                        path.chmod(expected)

    def test_descriptor_owner_and_group(self):
        fstat = os.fstat
        for path in (self.base, self.policy, self.catalog, self.grant):
            for field in (stat.ST_UID, stat.ST_GID):
                with self.subTest(path=path.name, field=field):
                    inode = path.stat().st_ino

                    def changed(fd):
                        info = fstat(fd)
                        if info.st_ino != inode:
                            return info
                        values = list(info)
                        values[field] += 1
                        return os.stat_result(values)

                    with patch.object(os, 'fstat', changed):
                        allowed = path == self.base and field == stat.ST_GID
                        self.assertEqual(self.request()[0], 0 if allowed else 1)

    def test_linux_acl_or_unknown_denied(self):
        for path in (self.policy, self.catalog, self.grant):
            for kind in ('access', 'default') if path == self.policy else ('access',):
                with self.subTest(path=path.name, kind=kind):
                    def acl(fd, name):
                        if (os.fstat(fd).st_ino == path.stat().st_ino
                                and name == 'system.posix_acl_' + kind):
                            return b'acl'
                        raise OSError(errno.ENODATA, 'absent')

                    with patch.object(os, 'getxattr', acl):
                        self.assertEqual(self.request(), gate.DENIED)
        for error in (errno.EACCES, errno.ENOTSUP):
            with patch.object(os, 'getxattr', side_effect=OSError(error, 'unknown')):
                self.assertEqual(self.request(), gate.DENIED)

    def test_command_is_exact(self):
        self.assertEqual(self.request(['--manifest']), (1, 'denied'))
        for cmd in ('', 'sh', 'm1-status ', 'm1-status\n', 'm1-status;id', 'sudo', 'scp',
                    'm1-status ../profiles', 'm1-status --recipient foo', 'backup', 'verify', 'export'):
            self.env['SSH_ORIGINAL_COMMAND'] = cmd
            self.assertEqual(self.request(), (1, 'denied'))
        self.env.update(SSH_ORIGINAL_COMMAND='m1-status', SSH_TTY='tty')
        self.assertEqual(self.request(), (1, 'denied'))

    def test_forced_transport_contract(self):
        config = Path(__file__).with_name('m1-sshd.conf.example').read_text()
        lines = [s for s in config.splitlines() if s and not s.startswith('#')]
        self.assertEqual(len(lines), len({s.split()[0].lower() for s in lines}))
        for directive in ('AllowUsers doers-m1', 'AuthenticationMethods publickey',
                          'AuthorizedKeysFile /etc/doers-m1/authorized_keys',
                          'PermitUserEnvironment no', 'PermitUserRC no', 'PermitTTY no',
                          'DisableForwarding yes', 'PermitTunnel no',
                          'ForceCommand /usr/bin/python3.12 -I -S -B /usr/local/libexec/doers-m1.py'):
            self.assertIn(directive, lines)
        self.assertFalse(any(s.lower().startswith(('acceptenv', 'include', 'subsystem')) for s in lines))

    def test_wrong_owner_and_identity(self):
        with patch.object(gate, 'OWNER', -1), patch.object(gate, 'ANCHOR', self.base), \
                patch.object(gate, 'POLICY', self.policy), self.assertRaises(PermissionError):
            gate.approved()
        with patch.object(gate.pwd, 'getpwnam') as lookup, patch.object(gate, 'os') as system, \
                patch.object(grp, 'getgrnam') as group:
            group.return_value.gr_gid = 456
            lookup.return_value.pw_uid = system.getuid.return_value = system.geteuid.return_value = 123
            lookup.return_value.pw_gid = system.getgid.return_value = system.getegid.return_value = 456
            system.getgroups.return_value = [456]
            self.assertTrue(gate.identity_ok())
            group.return_value.gr_gid = 457
            self.assertFalse(gate.identity_ok())
            group.return_value.gr_gid = 456
            system.getgroups.return_value = [456, 0]
            self.assertFalse(gate.identity_ok())
            system.getgroups.return_value = []
            system.geteuid.return_value = 0
            self.assertFalse(gate.identity_ok())

    def test_identity_required_before_policy(self):
        with patch.object(gate, 'identity_ok', return_value=False):
            self.assertEqual(gate.dispatch([], self.env), (1, 'denied'))

    def test_only_authority_can_change_generated_profile(self):
        other = b'profiles/agent-fedcba9876544321'
        self.assertEqual(self.request([other.decode()]), (1, 'denied'))
        changed = self.record.replace(self.profile, other)
        self.grant.write_bytes(changed)
        self.assertEqual(self.request(), (1, 'denied'))
        self.catalog.write_bytes(changed)
        self.assertEqual(self.request(), (0, 'm1-v1 policy-only data-disabled'))

    def test_invalid_profile_even_when_records_match(self):
        for role in (b'profiles/snoop', b'profiles/default', b'root-no-profiles',
                     b'profiles/../' + self.profile, self.profile + b'/..',
                     self.profile[:-1], self.profile + b'0', self.profile[:-1] + b'F'):
            with self.subTest(role=role):
                for f in self.catalog, self.grant:
                    f.write_bytes(self.record.replace(self.profile, role))
                self.assertEqual(self.request(), (1, 'denied'))

    def test_scope_drift_and_invalid_catalog(self):
        for old, new in [(b'11111111-', b'33333333-'), (b'22222222-', b'33333333-'),
                         (b'1'*64, b'a'*64)]:
            self.grant.write_bytes(self.record.replace(old, new))
            self.assertEqual(self.request(), (1, 'denied'))
        for old, new in [(b'exclusive', b'shared'),
                         (b'root-no-profiles', b'root'), (b'office', b'provider'),
                         (b'1'*64, b'2'*64), (b'office', b'x'*4096)]:
            for f in self.catalog, self.grant:
                f.write_bytes(self.record.replace(old, new))
            self.assertEqual(self.request(), (1, 'denied'))

    def test_links_and_special_files(self):
        self.grant.unlink()
        self.grant.symlink_to(self.catalog)
        self.assertEqual(self.request(), (1, 'denied'))
        self.grant.unlink()
        os.link(self.catalog, self.grant)
        self.assertEqual(self.request(), (1, 'denied'))
        self.grant.unlink()
        os.mkfifo(self.grant)
        self.assertEqual(self.request(), (1, 'denied'))
        self.grant.unlink()
        self.grant.write_bytes(self.record)
        self.grant.chmod(0o640)
        self.policy.rename(self.base / 'outside')
        self.policy.symlink_to(self.base / 'outside')
        self.assertEqual(self.request(), (1, 'denied'))
