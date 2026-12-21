from contextlib import closing, redirect_stderr, redirect_stdout
import errno
import gzip
import hashlib
import io
import json
import sqlite3
import stat
import tarfile
import unittest
from unittest.mock import patch

import backup
import offsite
import progressive
import test_offsite


def pack(entries):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w') as archive:
        for name, data in entries:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return out.getvalue()


class ProgressiveTest(test_offsite.OffsiteFixture):
    def setUp(self):
        super().setUp()
        for path in [self.age, self.rclone]:
            with path.open('a') as script:
                script.write('\nimport os\nif os.getenv("FAIL") == __file__: sys.exit(9)\n')
        self.into = self.root / 'work'
        home = self.root / 'home'
        for profile in [home, home / 'profiles/b']:
            profile.mkdir(parents=True)
            with closing(sqlite3.connect(profile / 'state')) as db:
                db.execute('CREATE TABLE marker(value)')
                db.execute('INSERT INTO marker VALUES (?)', (profile.name,))
                db.commit()
            (profile / 'cache').write_bytes(profile.name.encode() * 16000)
        self.set_sources(self.sqlite_item, dict(name='home', kind='directory', path=str(home), sqlite='auto'))
        self.folder = self.create()
        self.object = json.loads(self.push().stdout)['object']
        self.target = self.bucket / self.object.split(':')[1]

        self.policy = self.root / 'expected.json'
        self.policy.write_text('{"home.tar.gz":["state","profiles/b/state"]}')

    def fetch(self, budget=65536, reserve=4096, strict=False, **env):
        options = ['--sqlite-policy', self.policy] if strict else []
        return self.offsite('fetch', '--object', self.object, '--identity', self.identity, '--into', self.into,
                            '--progressive', '--budget-bytes', budget, '--reserve-bytes', reserve, *options, **env)

    def rewrite(self, change=None, exclusions=None, duplicate=False):
        manifest = self.read_manifest(self.folder)
        item = manifest['items'][1]
        tree = io.BytesIO()
        with tarfile.open(self.folder / item['file']) as src, tarfile.open(fileobj=tree, mode='w:gz') as dst:
            for member in src:
                stream = src.extractfile(member) if member.isfile() else None
                data = stream.read() if stream else None
                if change and change[0] == member.name:
                    if change[1] is None:
                        continue
                    data = change[1]
                    member.size = len(data)
                dst.addfile(member, io.BytesIO(data) if data is not None else None)
        payload = tree.getvalue()
        item.update(size=len(payload), sha256=hashlib.sha256(payload).hexdigest())
        if exclusions:
            item.update(exclusions=exclusions, exclusions_sha256=backup.exclusion_digest(item['file'], exclusions))
        raw = json.dumps(manifest)
        if duplicate:
            raw = raw.replace('"sha256":', '"sha256":"x","sha256":', 1)
        entries = [('manifest.json', raw.encode()), ('example-db.sqlite', (self.folder/'example-db.sqlite').read_bytes()),
                   (item['file'], payload)]
        self.target.write_bytes(b'FAKEAGE' + pack([(self.folder.name+'/'+k, v) for k, v in entries])[::-1])

    def test_capacity(self):
        self.into.mkdir(mode=0o700)
        opts = ['--into', self.into, '--budget-bytes', 65536, '--reserve-bytes', 4096,
                '--capacity-class', 'expanded']
        estimate = self.offsite('capacity', '--manifest', self.manifest, *opts)
        exact = self.offsite('capacity', '--folder', self.folder, '--sqlite-policy', self.policy, *opts)
        fetched = self.offsite('fetch', '--object', self.object, '--identity', self.identity,
                               '--progressive', '--sqlite-policy', self.policy, *opts)
        for result in (estimate, exact, fetched):
            self.assertEqual(result.returncode, 0, result.stderr)
        for result in (estimate, exact):
            self.assertNotIn('home', result.stdout)
            self.assertNotIn(self.folder.name, result.stdout)
        plan, checked, received = map(lambda x: json.loads(x.stdout), (estimate, exact, fetched))
        self.assertFalse(plan['verified'])
        self.assertTrue(checked['verified'])
        for key in ('members', 'name_bytes', 'pax_bytes', 'peak_payload_bytes', 'allocation_bytes'):
            self.assertEqual(plan[key], checked[key])
            self.assertEqual(checked[key], received[key])
        self.assertEqual(checked['required_sqlite'], 2)
        for extra in (['--budget-bytes', 1], ['--reserve-bytes', 1 << 60]):
            failed = self.offsite('capacity', '--folder', self.folder, *opts, *extra)
            self.assertNotEqual(failed.returncode, 0)
            self.assertFalse(failed.stdout)
        self.assertFalse(list(self.into.iterdir()))

    def test_capacity_pax_across_artifacts(self):
        self.into.mkdir(mode=0o700)
        tree = self.root / 'tree'
        tree.mkdir()
        (tree / ('é' * 50)).mkdir()
        (tree / 'ref').symlink_to('é' * 50)
        self.set_sources(self.sqlite_item, dict(name='a' * 120, kind='directory', path=str(tree)))
        folder = self.create()
        opts = ['--into', self.into, '--budget-bytes', 65536, '--reserve-bytes', 4096]
        results = []
        for option, source in [('--manifest', self.manifest), ('--folder', folder)]:
            result = self.offsite('capacity', option, source, *opts)
            self.assertEqual(result.returncode, 0, result.stderr)
            totals = json.loads(result.stdout)
            self.assertEqual(totals['members'], 5)
            self.assertGreater(totals['pax_bytes'], 300)
            results.append((totals['name_bytes'], totals['pax_bytes']))
        self.assertEqual(*results)

    def test_capacity_boundaries(self):
        for tier, count, size in [('standard', 100000, 16 << 20), ('expanded', 130000, 32 << 20)]:
            for members, names in [(count, 1), (1, size), (count, size)]:
                # Precharge the previous archives, then parse a real final header.
                name = 'é' * 80
                payload = pack([(name, b'')])
                pax = tarfile.TarInfo.frombuf(payload[:512], 'utf8', 'strict').size
                total = pax + len(name.encode())
                for extra_count, extra_bytes in [(0, 0), (1, 0), (0, 1), (1, 1)]:
                    inv = progressive.Inventory(tier)
                    inv.members = members - 1 + extra_count
                    inv.charge(max(0, names - total) + extra_bytes)
                    def consume():
                        with progressive.checked_tar(io.BytesIO(payload), inv) as archive:
                            self.assertEqual(archive.next().name, name)
                            self.assertIsNone(archive.next())
                    if members + extra_count > count or names + extra_bytes > size:
                        with self.assertRaises(progressive.CapacityError):
                            consume()
                    else:
                        consume()
                        self.assertEqual(inv.pax, pax)
                        self.assertEqual(inv.names, max(total, names) + extra_bytes)

    def test_capacity_rejects_late_damage_and_private_errors(self):
        self.into.mkdir(mode=0o700)
        opts = ['--into', self.into, '--budget-bytes', 65536, '--reserve-bytes', 4096]
        with (self.folder / 'home.tar.gz').open('r+b') as data:
            data.seek(-1, 2)
            data.write(b'\xff')
        (self.root / 'home' / 'private').symlink_to('/outside')
        for option, source in [('--folder', self.folder), ('--manifest', self.manifest)]:
            failed = self.offsite('capacity', option, source, *opts)
            self.assertEqual(failed.returncode, 1)
            self.assertFalse(failed.stdout)
            self.assertNotIn('home', failed.stderr)
            self.assertFalse(list(self.into.iterdir()))

    def test_expected_databases(self):
        good = self.fetch(strict=True)
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(json.loads(good.stdout)['mode'], 'progressive-sqlite-policy')
        for name in ['state', 'profiles/b/state']:
            for data in [None, bytes(8192)]:
                self.rewrite((name, data))
                self.assertEqual(self.fetch().returncode, 0)
                self.rejected(strict=True)
        for name in ['state', 'PROFILES/b', 'profiles/b/STATE']:
            self.rewrite(exclusions={name: 'pattern'})
            self.rejected(strict=True)

    def test_policy_exact_and_nonempty(self):
        for policy in ['{}', '{"home.tar.gz":[]}', '{"other.tar.gz":["state"]}',
                       '{"home.tar.gz":["STATE"]}', '{"home.tar.gz":["./state"]}',
                       '{"home.tar.gz":["state","state"]}', '{"home.tar.gz":["state","STATE"]}',
                       '{"home.tar.gz":["missing"],"home.tar.gz":["state"]}']:
            self.policy.write_text(policy)
            self.rejected(strict=True)

    def test_duplicate_manifest_key(self):
        self.rewrite(duplicate=True)
        self.rejected()

    def test_limits(self):
        for key, limit in [('MAX_MEMBERS', 4), ('MAX_ARTIFACTS', 1), ('MAX_NAMES', 48), ('MAX_MANIFEST', 64)]:
            with self.subTest(key=key), patch.object(progressive, key, limit):
                code, out, _ = self.run_in_process()
                self.assertEqual((code, out), (1, ''))
                self.assertFalse(list(self.into.iterdir()))

    def test_tar_metadata_before_payload(self):
        for kind in [tarfile.XHDTYPE, tarfile.XGLTYPE, tarfile.GNUTYPE_LONGNAME, tarfile.GNUTYPE_SPARSE]:
            header = tarfile.TarInfo('meta')
            header.type, header.size = kind, 2**30
            with self.subTest(kind=kind), self.assertRaises(backup.BackupError):
                with progressive.checked_tar(io.BytesIO(header.tobuf())):
                    self.fail('accepted metadata')

    def test_pax_and_json_boundaries(self):
        name = 'á' * 100
        with progressive.checked_tar(io.BytesIO(pack([(name, b'')]))) as archive:
            self.assertEqual(archive.next().name, name)
            self.assertIsNone(archive.next())
        with self.assertRaises(backup.BackupError):
            progressive.read_json(io.BytesIO(b'[' * 65537), progressive.MAX_MANIFEST)
        self.policy.write_bytes(b' ' * progressive.MAX_POLICY + b'{}')
        self.assertIn('limite', self.rejected(strict=True))
        self.rewrite(exclusions={'absent': 'pattern'})
        with patch.object(progressive, 'MAX_EXCLUSIONS', 0):
            code, out, err = self.run_in_process()
            self.assertEqual((code, out), (1, ''))
            self.assertIn('limite', err)

    def rejected(self, **kwargs):
        result = self.fetch(**kwargs)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertNotIn('Traceback', result.stderr)
        self.assertFalse(self.into.exists() and list(self.into.iterdir()))
        return result.stderr

    def test_profiles_and_budget(self):
        self.assertIn('orçamento', self.rejected(budget=32768))
        self.assertIn('reserva', self.rejected(reserve=2**60))
        result = self.fetch()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['mode'], 'progressive-check')
        self.assertEqual(report['sqlite'], 3)
        self.assertEqual(report['files'], 5)
        self.assertFalse(list(self.into.iterdir()))

    def test_late_failure(self):
        for command in [self.age, self.rclone]:
            self.assertIn('decifrar', self.rejected(FAIL=str(command)))

    def run_in_process(self):
        argv = ['offsite.py', '--age', str(self.age), '--rclone', str(self.rclone), 'fetch',
                '--object', self.object, '--identity', str(self.identity), '--into', str(self.into),
                '--progressive', '--budget-bytes', '65536', '--reserve-bytes', '4096']
        out, err = io.StringIO(), io.StringIO()
        with patch('sys.argv', argv), patch.dict('os.environ', self.env), patch('os.umask'), \
                redirect_stdout(out), redirect_stderr(err):
            code = offsite.main()
        return code, out.getvalue(), err.getvalue()

    def test_private_batches_and_both_profiles(self):
        markers = []
        fsync = progressive.os.fsync

        def inspect(fd):
            fsync(fd)
            path, = self.into.iterdir()
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            data = path.read_bytes()
            if data.startswith(backup.SQLITE_HEADER):
                with closing(sqlite3.connect(path.as_uri() + '?immutable=1', uri=True)) as db:
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='marker'").fetchone():
                        markers.append(db.execute('SELECT value FROM marker').fetchone()[0])
            else:
                markers.append(data[:4])

        with patch('os.fsync', inspect):
            code, _, err = self.run_in_process()
        self.assertEqual(code, 0, err)
        self.assertCountEqual(markers, ['home', 'b', b'home', b'bbbb'])

    def test_damaged_temporary_is_not_verified(self):
        fsync = progressive.os.fsync

        def damage(fd):
            fsync(fd)
            path, = self.into.iterdir()
            if path.stat().st_size == 64000:
                with path.open('r+b') as stream:
                    stream.write(b'!')

        with patch('os.fsync', damage):
            code, out, _ = self.run_in_process()
        self.assertEqual((code, out), (1, ''))
        self.assertFalse(list(self.into.iterdir()))

    def test_enospc_no_success_or_residue(self):
        with patch('os.fsync', side_effect=OSError(errno.ENOSPC, 'full')):
            code, out, err = self.run_in_process()
        self.assertEqual((code, out), (1, ''))
        self.assertIn('ENOSPC', err)
        self.assertFalse(list(self.into.iterdir()))

    def test_exclusion_and_artifact_digests(self):
        for change in [dict(exclusions={'cache': 'pattern'}), dict(sha256='0'*64),
                       dict(exclusions={'cache': 'pattern'}, exclusions_sha256=backup.exclusion_digest(
                           'home.tar.gz', {'cache': 'pattern'}))]:
            manifest = self.read_manifest(self.folder)
            manifest['items'][1].update(change)
            entries = [('manifest.json', json.dumps(manifest).encode())]
            entries.extend((item['file'], (self.folder/item['file']).read_bytes()) for item in manifest['items'])
            payload = pack([(self.folder.name+'/'+name, data) for name, data in entries])
            self.target.write_bytes(b'FAKEAGE'+payload[::-1])
            self.rejected()

    def test_global_inventory_and_end(self):
        entries = [(self.folder.name + '/' + name, (self.folder / name).read_bytes())
                   for name in ['manifest.json', 'example-db.sqlite', 'home.tar.gz']]
        good = pack(entries)
        for bad in [good[:-1], good[:-512]+b'x'*512, good+good, pack(entries[:-1]),
                    pack(entries+[entries[-1]]), pack(entries+[(self.folder.name+'/extra', b'')]),
                    pack(entries[:-1]+[(entries[-1][0], entries[-1][1][:-1]+b'x')])]:
            self.target.write_bytes(b'FAKEAGE' + bad[::-1])
            self.rejected()

    def test_inner_failures_with_matching_digest(self):
        tree = pack([('a', b'x')])
        for data in [gzip.compress(tree)[:-1], gzip.compress(tree[:1536]), gzip.compress(tree+b'x'),
                     gzip.compress(pack([('a', b'x'), ('a', b'z')])), gzip.compress(pack([('../a', b'x')])),
                     gzip.compress(pack([('bad', backup.SQLITE_HEADER + bytes(500))])),
                     gzip.compress(pack([('db-wal', b'x'), ('db', (self.folder/'example-db.sqlite').read_bytes())]))]:
            manifest = self.read_manifest(self.folder)
            manifest['items'][1].update(size=len(data), sha256=hashlib.sha256(data).hexdigest())
            outer = pack([(self.folder.name+'/'+name, payload) for name, payload in [
                ('manifest.json', json.dumps(manifest).encode()),
                ('example-db.sqlite', (self.folder/'example-db.sqlite').read_bytes()), ('home.tar.gz', data)]])
            self.target.write_bytes(b'FAKEAGE'+outer[::-1])
            self.rejected()


if __name__ == '__main__':
    unittest.main()
