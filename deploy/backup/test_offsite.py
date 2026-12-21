import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest

import backup
from test_backup import BackupFixture

OFFSITE = Path(__file__).resolve().with_name("offsite.py")

# Stand-ins for age and rclone: same arguments, a local folder as the bucket.
FAKE_AGE = textwrap.dedent("""\
    #!{python}
    import sys
    args = sys.argv[1:]
    data = sys.stdin.buffer.read()
    if args[:2] == ["--encrypt", "-R"] and open(args[2]).read().startswith("age1"):
        try:
            sys.stdout.buffer.write(b"FAKEAGE" + data[::-1])
        except BrokenPipeError:
            # Exercise relay failure independently of either process's exit code.
            sys.exit(0)
    elif args[:2] == ["--decrypt", "-i"] and open(args[2]).read().startswith("AGE-SECRET-KEY"):
        if not data.startswith(b"FAKEAGE"):
            sys.exit(1)
        sys.stdout.buffer.write(data[7:][::-1])
    else:
        sys.exit(2)
""")
FAKE_RCLONE = textwrap.dedent("""\
    #!{python}
    import json, os, sys
    from pathlib import Path
    args = sys.argv[1:]
    if args[:1] == ["--config"]:
        args = args[2:]
    root = Path(os.environ["FAKE_BUCKET"])
    def local(remote):
        return root / remote.split(":", 1)[1]
    if os.environ.get("FAKE_RCLONE_FAIL") == args[0]:
        sys.stdin.buffer.read() if args[0] == "rcat" else None
        sys.exit(3)
    if args[0] == "rcat":
        target = local(args[1]); target.parent.mkdir(parents=True, exist_ok=True)
        if os.environ.get("FAKE_CLOSE_PIPE"):
            target.write_bytes(b"")
            sys.exit(0)
        target.write_bytes(sys.stdin.buffer.read())
    elif args[0] == "cat":
        sys.stdout.buffer.write(local(args[1]).read_bytes())
    elif args[:2] == ["lsjson", "--stat"]:
        (root / 'stat-called').touch()
        size = local(args[2]).stat().st_size + int(os.environ.get("FAKE_SIZE_SKEW", "0"))
        print(json.dumps({{"Size": size}}))
    else:
        sys.exit(4)
""")


class OffsiteFixture(BackupFixture):
    def setUp(self):
        super().setUp()
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        self.age = bin_dir / "age"
        self.rclone = bin_dir / "rclone"
        for path, body in ((self.age, FAKE_AGE), (self.rclone, FAKE_RCLONE)):
            path.write_text(body.format(python=sys.executable))
            path.chmod(0o700)
        self.bucket = self.root / "bucket"
        self.recipients = self.root / "recipients.txt"
        self.recipients.write_text("age1fixturepublickey\n")
        self.identity = self.root / "identity.txt"
        self.identity.write_text("AGE-SECRET-KEY-FIXTURE\n")
        self.env = {**os.environ, "FAKE_BUCKET": str(self.bucket), "TMPDIR": str(self.root)}

    def offsite(self, *args, **env):
        return subprocess.run(
            [sys.executable, str(OFFSITE), "--age", str(self.age), "--rclone", str(self.rclone), *map(str, args)],
            capture_output=True, text=True, timeout=30, env={**self.env, **env})

    def push(self, **env):
        return self.offsite("push", "--destination", self.destination, "--recipients", self.recipients,
                            "--remote", "offsite:doers/vps", **env)


class OffsiteTest(OffsiteFixture):
    def test_r2_push_aliases(self):
        folder = self.create()
        outside = self.root / 'outside'
        outside.mkdir()
        for name, target, dest in [('alias', self.destination, 'alias'), ('parent', self.root, 'parent/backups'),
                                   ('backups/offsite', outside, 'backups')]:
            with self.subTest(name=name):
                (self.root / name).symlink_to(target)
                result = self.offsite('push', '--destination', self.root / dest, '--recipients',
                                      self.recipients, '--remote', 'offsite:test')
                self.assertEqual(result.returncode, 1)
                self.assertFalse(self.bucket.exists())
                self.assertEqual(list(outside.iterdir()), [])
                self.assertFalse((self.destination / 'offsite' / (folder.name + '.json')).exists())

    def test_r2_closed_upload_pipe_even_with_zero_exit(self):
        (self.age.parent / 'payload').write_bytes(os.urandom(2 * backup.CHUNK_SIZE))
        self.set_sources(dict(name='home', kind='directory', path=str(self.age.parent)))
        self.create()
        result = self.push(FAKE_CLOSE_PIPE='1')
        self.assertEqual(result.returncode, 1)
        self.assertFalse((self.bucket / 'stat-called').exists())
        self.assertNotIn('Traceback', result.stderr)
        self.assertFalse((self.destination / 'offsite').exists())

    def test_r2_refuses_link_in_place_of_receipt(self):
        folder = self.create()
        receipts = self.destination / 'offsite'
        receipts.mkdir()
        (receipts / (folder.name + '.json')).symlink_to(self.manifest)
        self.assertEqual(self.push().returncode, 1)
        self.assertFalse(self.bucket.exists())

    def test_r2_producer_failure_no_receipt(self):
        self.set_sources(dict(name='home', kind='directory', path=str(self.age.parent)))
        folder = self.create()
        artifact = folder / 'home.tar.gz'
        artifact.rename(self.root / 'original')
        artifact.symlink_to(self.root / 'original')
        result = self.push()
        self.assertFalse((self.destination / 'offsite').exists(), result.stderr)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('Traceback', result.stderr)

    def test_push_encrypts_uploads_records_receipt_and_fetch_verifies(self):
        self.create()
        folder = self.create()
        result = self.push()
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads(result.stdout)
        self.assertEqual(record["backup"], folder.name)
        stored = self.bucket / "doers" / "vps" / (folder.name + ".tar.age")
        self.assertTrue(stored.read_bytes().startswith(b"FAKEAGE"))
        self.assertNotIn(b"fixture-db-content", stored.read_bytes())
        receipt = self.destination / "offsite" / (folder.name + ".json")
        self.assertEqual(stat.S_IMODE(receipt.stat().st_mode), 0o600)
        self.assertEqual(json.loads(receipt.read_text())["size"], stored.stat().st_size)
        # A second run with the same latest backup sends nothing.
        again = self.push()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("já enviado", again.stdout)
        restored = self.root / "restored"
        fetched = self.offsite("fetch", "--object", record["object"], "--identity", self.identity,
                               "--into", restored)
        self.assertEqual(fetched.returncode, 0, fetched.stderr)
        self.assertIn("restauração verificada", fetched.stdout)
        self.assertEqual(sorted(os.listdir(restored / folder.name)), ["example-db.sqlite", "manifest.json"])

    def test_fetch_refuses_preexisting_stamp_link(self):
        folder = self.create()
        record = json.loads(self.push().stdout)
        into = self.root / 'into'
        outside = self.root / 'outside'
        into.mkdir()
        outside.mkdir()
        (into / folder.name).symlink_to(outside)
        result = self.offsite('fetch', '--object', record['object'], '--identity', self.identity, '--into', into)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(list(outside.iterdir()), [])

    def test_local_retention_ignores_the_receipt_folder(self):
        self.create()
        self.assertEqual(self.push().returncode, 0)
        self.create("--keep", "1")
        self.assertTrue((self.destination / "offsite").is_dir())

    def test_upload_failure_or_size_mismatch_leaves_no_receipt(self):
        self.create()
        for env in ({"FAKE_RCLONE_FAIL": "rcat"}, {"FAKE_SIZE_SKEW": "1"}):
            result = self.push(**env)
            self.assertEqual(result.returncode, 1, env)
            self.assertFalse((self.destination / "offsite").exists(), env)

    def test_push_refuses_without_valid_backup_or_with_bad_remote(self):
        self.destination.mkdir(mode=0o700)
        self.assertEqual(self.push().returncode, 1)
        self.create()
        bad = self.offsite("push", "--destination", self.destination, "--recipients", self.recipients,
                           "--remote", "no-colon")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("remoto inválido", bad.stderr)

    def test_fetch_with_wrong_identity_fails_without_partial_success(self):
        self.create()
        record = json.loads(self.push().stdout)
        wrong = self.root / "wrong.txt"
        wrong.write_text("not-a-key\n")
        result = self.offsite("fetch", "--object", record["object"], "--identity", wrong,
                              "--into", self.root / "restored")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("restauração verificada", result.stdout)

    def test_fetch_rejects_unsafe_members(self):
        import io
        import tarfile
        payload = io.BytesIO()
        with tarfile.open(fileobj=payload, mode="w") as archive:
            info = tarfile.TarInfo("../escape")
            info.size = 1
            archive.addfile(info, io.BytesIO(b"x"))
        target = self.bucket / "doers" / "evil.tar.age"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"FAKEAGE" + payload.getvalue()[::-1])
        result = self.offsite("fetch", "--object", "offsite:doers/evil.tar.age", "--identity", self.identity,
                              "--into", self.root / "restored")
        self.assertEqual(result.returncode, 1)
        self.assertFalse((self.root / "escape").exists())


if __name__ == "__main__":
    unittest.main()
