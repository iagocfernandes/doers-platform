import json
import os
import tarfile
from unittest.mock import patch

import backup
from test_offsite import OffsiteFixture


class LinkTest(OffsiteFixture):
    def setUp(self):
        super().setUp()
        self.home = self.root / 'home'
        self.home.mkdir()
        self.set_sources(dict(name='home', kind='directory', path=str(self.home), sqlite='auto'))

    def plan(self, code=0):
        run = self.cli('--manifest', self.manifest, '--plan')
        self.assertEqual(run.returncode, code, run.stderr)
        return json.loads(run.stdout)['sources'][0]

    def test_restore_and_fetch(self):
        files = ['cache/uv/a', 'venv/lib/a', 'workspace/a/.git/objects/o', 'workspace/b/.git/objects/o']
        for index, name in enumerate(files):
            path = self.home / name
            path.parent.mkdir(parents=True)
            if index % 2:
                os.link(self.home / files[index-1], path)
            else:
                path.write_text(name)
        links = {'absolute': self.home / files[0], 'venv/bin': '../cache/uv', 'broken': 'absent'}
        for name, target in links.items():
            (self.home / name).symlink_to(target)
        report = self.plan()
        self.assertEqual((report['hardlink_groups'], report['hardlink_names'], report['internal_links']), (2, 4, 3))
        folder = self.create()
        archive = folder / 'home.tar.gz'
        with tarfile.open(archive) as tar:
            self.assertEqual(sum(m.isfile() for m in tar), 2)
        tree = self.root / 'tree'
        backup.restore_tar(archive, tree, links_sha256=self.read_manifest(folder)['items'][0]['links_sha256'])
        self.assertEqual({str(p.relative_to(tree)) for p in tree.rglob('*')},
                         {str(p.relative_to(self.home)) for p in self.home.rglob('*')})
        for name in files:
            self.assertEqual((tree / name).read_bytes(), (self.home / name).read_bytes())
            self.assertEqual((tree / name).stat().st_nlink, 1)
        self.assertEqual(os.readlink(tree / 'absolute'), files[0])
        self.assertEqual(os.readlink(tree / 'broken'), 'absent')
        self.assertEqual((tree / 'venv/bin/a').read_text(), files[0])
        self.assertEqual(self.cli('--verify', folder).returncode, 0)
        obj = json.loads(self.push().stdout)['object']
        for mode in [[], ['--progressive', '--budget-bytes', '65536', '--reserve-bytes', '4096']]:
            run = self.offsite('fetch', '--object', obj, '--identity', self.identity,
                               '--into', self.root / f'into{len(mode)}', *mode)
            self.assertEqual(run.returncode, 0, run.stderr)

    def test_external_inode_and_profile(self):
        path = self.home / 'file'
        path.touch()
        (self.home / 'profiles/b').mkdir(parents=True)
        for other in [self.root / 'outside', self.home / 'profiles/b/file']:
            os.link(path, other)
            self.assertGreater(self.plan(1)['blocked_hardlink_names'], 0)
            run = self.cli('--manifest', self.manifest, '--destination', self.destination)
            self.assertIn('hard link', run.stderr)
            self.assertFalse(self.destination.exists())
            other.unlink()

    def test_scope_and_indirect_escape(self):
        (self.home / 'profiles/a').mkdir(parents=True)
        for name, target in {'root': '.', 'via': 'root/profiles/b', 'escape': 'root/../secret',
                             'external': '../outside', 'profiles/a/cross': '../b',
                             'profiles/a/local': 'missing'}.items():
            (self.home / name).symlink_to(target)
        report = self.plan(1)
        self.assertEqual(set(report['unclassified_links']), {'via', 'escape', 'external', 'profiles/a/cross'})
        self.assertEqual(report['internal_links'], 2)

    def test_corrupt_links_even_after_artifact_rehash(self):
        (self.home / 'a').write_bytes(b'abc')
        os.link(self.home / 'a', self.home / 'b')
        (self.home / 's').symlink_to('a')
        for change in ('proof', 'escape', 'missing', 'content'):
            with self.subTest(change=change):
                folder = self.create()
                path = folder / 'home.tar.gz'
                with tarfile.open(path) as source, tarfile.open(self.root / 'new', 'w:gz') as output:
                    for member in source:
                        data = source.extractfile(member) if member.isfile() else None
                        if member.islnk() and change == 'proof':
                            member.pax_headers['DOERS.link'] = '4:' + '0' * 64
                        if member.issym() and change == 'escape':
                            member.linkname = '../outside'
                            member.pax_headers['DOERS.link'] = backup.link_hash(member.linkname)
                        if member.issym() and change == 'missing':
                            continue
                        if member.isfile() and change == 'content':
                            member.size = 1
                        output.addfile(member, data)
                (self.root / 'new').replace(path)
                self.set_artifact_hash(folder, path.name)
                self.assertEqual(self.cli('--verify', folder).returncode, 1)
                tree = self.root / 'refused'
                with self.assertRaises(backup.BackupError):
                    backup.restore_tar(path, tree, links_sha256=self.read_manifest(folder)['items'][0]['links_sha256'])
                self.assertFalse(tree.exists())

    def test_unicode_alias_map(self):
        aliases = {'café': '.', 'via': 'cafe\u0301/profiles/b/tag', 'ok': 'café/local'}
        self.assertEqual(set(backup.unsafe_chains(aliases)), {'via'})
        for other in ('cafe\u0301', 'CAFÉ'):
            collision = {'café': '.', other: 'local', 'via': 'café/profiles/b/tag'}
            for order in (collision, dict(reversed(collision.items()))):
                self.assertEqual(set(backup.unsafe_chains(order)), set(collision))

    def unicode_home(self):
        (self.home / 'profiles/b').mkdir(parents=True)
        (self.home / 'profiles/b/tag').write_text('B')
        (self.home / 'café').symlink_to('.')
        (self.home / 'via').symlink_to('cafe\u0301/profiles/b/tag')

    def test_unicode_plan_and_create(self):
        self.unicode_home()
        (self.home / 'local').write_text('A')
        (self.home / 'ok').symlink_to('café/local')
        self.assertEqual(set(self.plan(1)['unclassified_links']), {'via'})
        run = self.cli('--manifest', self.manifest, '--destination', self.destination)
        self.assertEqual(run.returncode, 1)
        self.assertFalse(self.destination.exists())
        (self.home / 'via').unlink()
        folder = self.create()
        tree = self.root / 'tree'
        backup.restore_tar(folder / 'home.tar.gz', tree, links_sha256=self.read_manifest(folder)['items'][0]['links_sha256'])
        self.assertEqual((tree / 'ok').read_text(), 'A')

    def test_unicode_legacy_artifact_refused_by_readers(self):
        import offsite
        from test_progressive import pack

        self.unicode_home()
        # Produce a legacy archive with correct PAX, inventory and artifact hashes.
        with patch.object(backup, 'unsafe_chains', lambda targets: iter(())):
            backup.create_backup(self.manifest, self.destination, 1)
        folder, = (p for p in self.destination.iterdir() if p.is_dir())
        tree = self.root / 'tree'
        digest = self.read_manifest(folder)['items'][0]['links_sha256']
        with self.assertRaisesRegex(backup.BackupError, 'cadeia'):
            backup.restore_tar(folder / 'home.tar.gz', tree, links_sha256=digest)
        self.assertFalse(tree.exists())
        self.assertEqual(self.cli('--verify', folder).returncode, 1)
        obj = offsite.remote_object('offsite:test', folder.name)
        target = self.bucket / obj.split(':')[1]
        target.parent.mkdir(parents=True)
        entries = [(folder.name + '/' + k, (folder / k).read_bytes()) for k in ('manifest.json', 'home.tar.gz')]
        target.write_bytes(b'FAKEAGE' + pack(entries)[::-1])
        for mode in [[], ['--progressive', '--budget-bytes', '65536', '--reserve-bytes', '4096']]:
            run = self.offsite('fetch', '--object', obj, '--identity', self.identity,
                               '--into', self.root / f'into{len(mode)}', *mode)
            self.assertEqual(run.returncode, 1, run.stdout)
            self.assertIn('cadeia', run.stderr)

    def test_directory_suffix_survives_rebase(self):
        (self.home / 'regular').write_text('A')
        (self.home / 'sub').mkdir()
        expected = {}
        for i, suffix in enumerate(('', '/', '/.')):
            for absolute in (True, False):
                name = f'sub/link{i}-{absolute}'
                raw = (str(self.home) if absolute else '..') + '/regular' + suffix
                (self.home / name).symlink_to(raw)
                expected[name] = '../regular' + suffix
                self.assertEqual((self.home / name).exists(), not suffix)
        folder = self.create()
        tree = self.root / 'tree'
        backup.restore_tar(folder / 'home.tar.gz', tree, links_sha256=self.read_manifest(folder)['items'][0]['links_sha256'])
        for name, target in expected.items():
            with self.subTest(name=name):
                self.assertEqual(os.readlink(tree / name), target)
                self.assertEqual((tree / name).exists(), (self.home / name).exists())
        self.assertEqual(self.cli('--verify', folder).returncode, 0)

    def test_swap(self):
        path = self.home / 'link'
        path.symlink_to('internal')
        original = backup.add_directory

        def swap(*args):
            path.unlink()
            path.symlink_to('other')
            original(*args)

        with patch.object(backup, 'add_directory', swap), self.assertRaises(backup.BackupError):
            backup.create_backup(self.manifest, self.destination, 1)
        self.assertFalse(list(self.destination.glob('*')))
