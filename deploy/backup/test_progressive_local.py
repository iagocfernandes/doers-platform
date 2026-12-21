"""Opt-in local measurement. No configured rclone remote or existing age identity."""
from contextlib import closing, redirect_stdout
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest

import backup

HERE = Path(__file__).resolve().parent
MIB = 1024 * 1024


def sample(root, done, peaks):
    while not done.wait(0.0005):
        logical = allocated = 0
        for folder, _, files in os.walk(root):
            for name in files:
                try:
                    info = (Path(folder) / name).stat()
                except FileNotFoundError:
                    continue
                logical += info.st_size
                allocated += info.st_blocks * 512
        peaks[0] = max(peaks[0], logical)
        peaks[1] = max(peaks[1], allocated)


@unittest.skipUnless(os.getenv('DOERS_LOCAL_AGE_TEST') == '1', 'requires age, age-keygen and rclone')
class LocalMeasurement(unittest.TestCase):
    def test_local_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            env = dict(HOME=str(root), PATH=os.environ['PATH'], TMPDIR=str(root))

            def run(*cmd, check=True):
                return subprocess.run(cmd, env=env, capture_output=True, text=True, check=check, timeout=60)

            identity = root / 'identity'
            public = root / 'recipients'
            run('age-keygen', '-o', identity)
            public.write_text(run('age-keygen', '-y', identity).stdout)
            config = root / 'local.conf'
            config.write_text('[fixture]\ntype = local\n')
            offsite = [sys.executable, HERE / 'offsite.py', '--rclone-config', config]
            home = root / 'home'
            for folder, marker in [(home, 'default'), (home / 'profiles/b', 'named')]:
                cache = folder / 'cache'
                cache.mkdir(parents=True)
                (cache / 'marker').write_text(marker)
                for i in range(4):
                    (cache / str(i)).write_bytes(os.urandom(MIB))
                with closing(sqlite3.connect(folder / 'state')) as db:
                    db.execute('CREATE TABLE t(marker)')
                    db.execute('INSERT INTO t VALUES (?)', (marker,))
                    db.commit()
            manifest = root / 'sources.json'
            manifest.write_text(json.dumps([dict(name='home', kind='directory', path=str(home), sqlite='auto')]))
            dest = root / 'backups'
            run(sys.executable, HERE / 'backup.py', '--manifest', manifest, '--destination', dest)
            result = run(*offsite, 'push', '--destination', dest, '--recipients', public,
                         '--remote', 'fixture:' + str(root / 'bucket'))
            obj = json.loads(result.stdout)['object']
            fetch = [*offsite, 'fetch', '--identity', identity, '--object', obj]
            policy = root / 'policy.json'
            policy.write_text('{"home.tar.gz":["state","profiles/b/state"]}')
            options = ['--progressive', '--budget-bytes', str(MIB), '--reserve-bytes', str(8*MIB),
                       '--sqlite-policy', policy]
            for mode, args in [('normal', []), ('progressive', options)]:
                work = root / mode
                work.mkdir(mode=0o700)
                env['TMPDIR'] = str(work)
                done = threading.Event()
                peaks = [0, 0]
                thread = threading.Thread(target=sample, args=(work, done, peaks))
                thread.start()
                try:
                    result = run(*fetch, '--into', work / 'into', *args)
                finally:
                    done.set()
                    thread.join()
                print(mode, 'sampled bytes (logical, allocated):', peaks)
                if args:
                    report = json.loads(result.stdout)
                    self.assertEqual(report['mode'], 'progressive-sqlite-policy')
                    self.assertEqual(report['required_sqlite'], 2)
                    self.assertEqual(report['sqlite'], 2)
                    self.assertEqual(report['files'], 12)
                    self.assertEqual(report['peak_payload_bytes'], MIB)
                    self.assertEqual(list(work.rglob('*')), [work / 'into'])
                else:
                    self.assertIn('restauração verificada', result.stdout)
                    archive, = work.rglob('home.tar.gz')
                    restored = root / 'restored'
                    with redirect_stdout(io.StringIO()):
                        backup.restore_tar(archive, restored)
                    for profile, marker in [(restored, 'default'), (restored / 'profiles/b', 'named')]:
                        self.assertEqual((profile / 'cache/marker').read_text(), marker)
                        uri = (profile / 'state').as_uri() + '?mode=ro&immutable=1'
                        with closing(sqlite3.connect(uri, uri=True)) as db:
                            self.assertEqual(db.execute('SELECT marker FROM t').fetchall(), [(marker,)])
            encrypted = Path(obj.split(':', 1)[1])
            with encrypted.open('r+b') as stream:
                stream.truncate(encrypted.stat().st_size - 1)
            bad = run(*fetch, '--into', work / 'into', *options, check=False)
            self.assertEqual(bad.returncode, 1)
            self.assertEqual(bad.stdout, '')
            self.assertFalse(list((work / 'into').iterdir()))
