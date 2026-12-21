from contextlib import closing
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from unittest.mock import patch

import backup


class BackupFixture(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name).resolve()
        self.destination = self.root / "backups"
        self.manifest = self.root / "sources.json"
        self.database = self.root / "test db #1.sqlite"
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute("CREATE TABLE records (value TEXT NOT NULL)")
                db.execute("INSERT INTO records VALUES ('fixture-db-content')")
        self.sqlite_item = {"name": "example-db", "kind": "sqlite", "path": str(self.database)}
        self.set_sources(self.sqlite_item)

    def set_sources(self, *items):
        self.manifest.write_text(json.dumps(items), encoding="utf-8")

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, str(Path(backup.__file__).resolve()), *map(str, args)],
            capture_output=True, text=True, timeout=15,
            env={**os.environ, "TMPDIR": str(self.root)},
        )

    def create(self, *args):
        result = self.cli("--manifest", self.manifest, "--destination", self.destination, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        stamp = result.stdout.splitlines()[0]
        self.assertRegex(stamp, backup.STAMP_PATTERN)
        return self.destination / stamp

    def read_manifest(self, folder):
        return json.loads((folder / "manifest.json").read_text(encoding="utf-8"))

    def set_artifact_hash(self, folder, filename):
        manifest = self.read_manifest(folder)
        for item in manifest["items"]:
            if item["file"] == filename:
                payload = (folder / filename).read_bytes()
                item["size"] = len(payload)
                item["sha256"] = hashlib.sha256(payload).hexdigest()
        (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


class PolicyTest(BackupFixture):
    def setUp(self):
        super().setUp()
        self.home = self.root / 'home'
        self.home.mkdir()
        self.item = dict(name='home', kind='directory', path=str(self.home), sqlite='auto')
        self.set_sources(self.item)

    def test_r2_status_disjoint_before_changes(self):
        (self.home / 'private').write_text('x')
        self.set_sources(dict(self.item, exclude=['private']))
        folder = self.create()
        original = (folder / backup.MANIFEST).read_bytes()
        alias = self.root / 'alias'
        alias.symlink_to(self.destination)
        for status in (self.destination, folder, self.destination / 'new', self.root, alias, alias / 'new'):
            with self.subTest(status=status):
                result = self.cli('--publish-status', self.destination, status)
                self.assertEqual(result.returncode, 1)
                self.assertEqual((folder / backup.MANIFEST).read_bytes(), original)
                for path in (self.root, self.destination, folder):
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
                self.assertFalse((self.destination / 'new').exists())

    def test_r2_excluded_db_sidecars(self):
        self.set_sources(dict(self.item, exclude=['state', 'notes']))
        (self.home / 'notes').write_text('plain')
        (self.home / 'notes-wal').write_text('keep')
        with closing(sqlite3.connect(self.home / 'state')) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE data (value TEXT)')
            with db:
                db.execute("INSERT INTO data VALUES ('excluded-marker')")
            self.assertIn(b'excluded-marker', (self.home / 'state-wal').read_bytes())
            plan = self.cli('--plan', '--manifest', self.manifest)
            folder = self.create()
            with tarfile.open(folder / 'home.tar.gz') as archive:
                self.assertEqual(archive.getnames(), ['notes-wal'])
                self.assertEqual(archive.extractfile('notes-wal').read(), b'keep')
            expected = {'state': 'pattern', 'notes': 'pattern', 'state-wal': 'sqlite-sidecar',
                        'state-shm': 'sqlite-sidecar'}
            self.assertEqual(self.read_manifest(folder)['items'][0]['exclusions'], expected)
            self.assertEqual(json.loads(plan.stdout)['sources'][0]['exclusions'], expected)
            (self.home / 'state-journal').symlink_to(self.database)
            self.assertEqual(self.cli('--plan', '--manifest', self.manifest).returncode, 1)
            self.assertEqual(self.cli('--manifest', self.manifest, '--destination', self.destination).returncode, 1)

    def test_unclassified_link_blocks_publication(self):
        (self.home / 'alias').symlink_to('profiles/b/state')
        result = self.cli('--manifest', self.manifest, '--destination', self.destination)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertFalse(self.destination.exists())
        self.assertEqual(self.cli('--plan', '--manifest', self.manifest).returncode, 1)

    def test_two_profiles_cache_and_sqlite_restored_without_aliases(self):
        profiles = {Path('.'): 'default', Path('profiles/b'): 'named'}
        for base, marker in profiles.items():
            home = self.home / base
            (home / 'cache').mkdir(parents=True)
            (home / 'cache/data.sock').write_text(marker)
            (home / 'cache/data.sock-wal').write_text(marker)
            db = sqlite3.connect(home / 'cache/state.db')
            self.addCleanup(db.close)
            db.execute('PRAGMA journal_mode=WAL')
            with db:
                db.execute('CREATE TABLE markers (name TEXT)')
                db.execute('INSERT INTO markers VALUES (?)', (marker,))
        links = {'internal': 'cache/data.sock', 'external': str(self.database),
                 'profiles/b/cross': '../../cache/state.db', 'broken': 'absent'}
        for name, target in links.items():
            (self.home / name).symlink_to(target)
        plan = self.cli('--plan', '--manifest', self.manifest)
        self.assertEqual(plan.returncode, 1)
        approved = {k: hashlib.sha256(os.fsencode(v)).hexdigest() for k, v in links.items()}
        self.assertEqual(json.loads(plan.stdout)['sources'][0]['unclassified_links'],
                         {k: approved[k] for k in ('external', 'profiles/b/cross')})
        template = Path(backup.__file__).parent / 'manifests/teste-controlado.json'
        for source in backup.read_sources(template):
            self.assertFalse(set(source.exclude) & {'cache', '.cache', '*.sock', 'sockets'})
        self.set_sources(dict(self.item, exclude_links=approved))
        folder = self.create()
        result = self.cli('--verify', folder)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count('sqlite ok'), 2)
        item = self.read_manifest(folder)['items'][0]
        self.assertNotIn(str(self.database), json.dumps(item))
        tree = self.root / 'restored'
        backup.restore_tar(folder / item['file'], tree, item['exclusions'])
        for name, digest in approved.items():
            self.assertEqual(item['exclusions'][name], 'symlink:' + digest)
            self.assertFalse(os.path.lexists(tree / name))
        for base, marker in profiles.items():
            cache = tree / base / 'cache'
            for name in ('data.sock', 'data.sock-wal'):
                self.assertEqual((cache / name).read_text(), marker)
            with closing(sqlite3.connect(cache / 'state.db')) as db:
                self.assertEqual(db.execute('SELECT name FROM markers').fetchall(), [(marker,)])
        status = self.root / 'status'
        self.assertEqual(self.cli('--publish-status', self.destination, status).returncode, 0)
        self.assertNotIn('exclusions', self.read_manifest(status / folder.name)['items'][0])
        (self.home / 'internal').unlink()
        (self.home / 'internal').symlink_to('profiles/b/cache/state.db')
        self.assertEqual(self.cli('--manifest', self.manifest, '--destination', self.destination).returncode, 1)

    def test_inventory_integrity_conflicts_and_legacy(self):
        (self.home / 'data').touch()
        folder = self.create()
        manifest = self.read_manifest(folder)
        item = manifest['items'][0]
        for name in ('other', '../escape', 'data'):
            item['exclusions'] = {name: 'socket'}
            if name != 'other':
                item['exclusions_sha256'] = backup.exclusion_digest(item['file'], item['exclusions'])
            (folder / 'manifest.json').write_text(json.dumps(manifest))
            self.assertEqual(self.cli('--verify', folder).returncode, 1)
        del item['exclusions'], item['exclusions_sha256']
        (folder / 'manifest.json').write_text(json.dumps(manifest))
        self.assertEqual(self.cli('--verify', folder).returncode, 1)
        del manifest['exclusion_policy']
        (folder / 'manifest.json').write_text(json.dumps(manifest))
        self.assertEqual(self.cli('--verify', folder).returncode, 0)

    def test_no_glob_bypass_or_linked_sqlite(self):
        self.set_sources(dict(self.item, exclude=['*.sock']))
        path = self.home / 'special.sock'
        for make in (lambda: os.mkfifo(path), lambda: path.symlink_to('../missing'),
                     lambda: os.link(self.database, path)):
            make()
            self.assertEqual(self.cli('--manifest', self.manifest, '--destination', self.destination).returncode, 1)
            path.unlink()
        alias = self.home / 'alias'
        alias.symlink_to(self.root)
        self.set_sources(dict(self.sqlite_item, path=str(alias / self.database.name)))
        self.assertEqual(self.cli('--plan', '--manifest', self.manifest).returncode, 1)
        self.set_sources(self.sqlite_item)
        Path(str(self.database) + '-wal').symlink_to('missing')
        self.assertEqual(self.cli('--manifest', self.manifest, '--destination', self.destination).returncode, 1)

    def test_tar_rejects_profile_aliases_even_after_rehash(self):
        folder = self.create()
        path = folder / 'home.tar.gz'
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE):
            with tarfile.open(path, 'w:gz') as archive:
                member = tarfile.TarInfo('profiles')
                member.type = kind
                member.linkname = 'cache' if kind != tarfile.FIFOTYPE else ''
                archive.addfile(member)
            self.set_artifact_hash(folder, path.name)
            self.assertIn('entrada insegura', self.cli('--verify', folder).stderr)

    def test_unix_socket_without_suffix(self):
        # Use a short relative bind path even when TMPDIR is long on macOS.
        with socket.socket(socket.AF_UNIX) as sock:
            previous = Path.cwd()
            try:
                os.chdir(self.home)
                sock.bind('channel')
            finally:
                os.chdir(previous)
            folder = self.create()
            plan = self.cli('--plan', '--manifest', self.manifest)
            self.assertEqual(plan.returncode, 0, plan.stderr)
            self.assertEqual(json.loads(plan.stdout)['sources'][0]['exclusions'], {'channel': 'socket'})
            self.assertEqual(self.read_manifest(folder)['items'][0]['exclusions'], {'channel': 'socket'})
            self.assertEqual(self.cli('--verify', folder).returncode, 0)


class BackupTest(BackupFixture):
    def test_backup_and_verify_directory_and_sqlite(self):
        source = self.root / "profile"
        (source / "cache").mkdir(parents=True)
        (source / "nested" / "empty").mkdir(parents=True)
        (source / "nested" / "skip").mkdir()
        (source / "cache" / "discard").write_text("fixture-cache", encoding="utf-8")
        (source / "nested" / "skip" / "discard").write_text("fixture-skip", encoding="utf-8")
        (source / "nested" / "trace.log").write_text("fixture-log", encoding="utf-8")
        (source / "nested" / "ok.txt").write_text("fixture-directory-content", encoding="utf-8")
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "external.txt").write_text("fixture-outside-content", encoding="utf-8")
        (source / "outside-link").symlink_to(outside, target_is_directory=True)
        (source / "file-link").symlink_to(outside / "external.txt")
        (source / "inside-link").symlink_to("nested/ok.txt")
        self.set_sources(self.sqlite_item, {
            "name": "example-profile", "kind": "directory", "path": str(source),
            "exclude": ["cache", "*.log", "nested/skip"],
            "exclude_links": {p.name: hashlib.sha256(os.fsencode(os.readlink(p))).hexdigest()
                              for p in source.glob('*-link')},
        })

        folder = self.create()
        self.assertEqual(stat.S_IMODE(self.destination.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
        self.assertEqual(
            {entry.name for entry in folder.iterdir()},
            {"example-db.sqlite", "example-profile.tar.gz", "manifest.json"},
        )
        for entry in folder.iterdir():
            self.assertEqual(stat.S_IMODE(entry.stat().st_mode), 0o600)
        manifest = self.read_manifest(folder)
        for item in manifest["items"]:
            payload = (folder / item["file"]).read_bytes()
            self.assertEqual(item["size"], len(payload))
            self.assertEqual(item["sha256"], hashlib.sha256(payload).hexdigest())
            self.assertNotIn(str(self.root), json.dumps(item))
        with tarfile.open(folder / "example-profile.tar.gz", "r:gz") as archive:
            self.assertEqual(archive.getnames(), ["nested", "nested/empty", "nested/ok.txt"])
            with archive.extractfile("nested/ok.txt") as archived:
                self.assertEqual(archived.read(), b"fixture-directory-content")

        verified = self.cli("--verify", folder)
        self.assertEqual(verified.returncode, 0, verified.stderr)
        self.assertIn('"nested/ok.txt" 25', verified.stdout)
        self.assertNotIn("fixture-directory-content", verified.stdout)
        self.assertNotIn("fixture-db-content", verified.stdout)
        self.assertEqual(list(self.root.glob("doers-restore-*")), [])

    def test_sqlite_online_copy_during_a_committed_wal_write(self):
        connect = sqlite3.connect
        with closing(connect(self.database)) as setup:
            self.assertEqual(setup.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
            with setup:
                setup.execute("CREATE TABLE filler (data BLOB)")
                setup.execute("INSERT INTO filler VALUES (zeroblob(2097152))")

        first_step = threading.Event()
        write_complete = threading.Event()
        writer_errors = []

        def write_concurrently():
            try:
                with closing(connect(self.database)) as writer:
                    if not first_step.wait(timeout=5):
                        raise AssertionError("o backup não iniciou")
                    with writer:
                        writer.executemany("INSERT INTO records VALUES (?)", [("one",), ("two",)])
            except Exception as error:
                writer_errors.append(error)
            finally:
                write_complete.set()

        class ObservedConnection(sqlite3.Connection):
            def backup(self, target, *, pages):
                def progress(status, remaining, total):
                    if remaining and not first_step.is_set():
                        first_step.set()
                        if not write_complete.wait(timeout=5):
                            raise AssertionError("a escrita concorrente não terminou")

                return super().backup(target, pages=pages, progress=progress)

        def traced_connect(path, **kwargs):
            if kwargs.get("uri") and path.endswith("?mode=ro"):
                return connect(path, factory=ObservedConnection, **kwargs)
            return connect(path, **kwargs)

        writer = threading.Thread(target=write_concurrently)
        output = self.root / "snapshot.sqlite"
        writer.start()
        try:
            with patch.object(backup.sqlite3, "connect", traced_connect):
                backup.backup_sqlite(self.database, output)
        finally:
            writer.join(timeout=7)
        self.assertFalse(writer.is_alive())
        self.assertEqual(writer_errors, [])
        self.assertTrue(first_step.is_set())
        self.assertEqual(list(self.root.glob("snapshot.sqlite-*")), [])
        with closing(connect(output)) as restored:
            self.assertEqual(restored.execute("PRAGMA journal_mode").fetchone(), ("delete",))
            self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            values = restored.execute("SELECT value FROM records ORDER BY rowid").fetchall()
        self.assertEqual(values, [("fixture-db-content",), ("one",), ("two",)])

    def test_retention_preserves_unowned_directories(self):
        first = self.create("--keep", 2)
        second = self.create("--keep", 2)
        unowned = self.destination / "20000101T000000.000000Z"
        unowned.mkdir()
        (unowned / "manifest.json").write_text('{"items":[]}', encoding="utf-8")
        unmanaged_extra = self.destination / "20000102T000000.000000Z"
        shutil.copytree(first, unmanaged_extra)
        stamped = self.read_manifest(unmanaged_extra)
        stamped["created_at"] = unmanaged_extra.name
        (unmanaged_extra / "manifest.json").write_text(json.dumps(stamped), encoding="utf-8")
        (unmanaged_extra / "unmanaged").touch()
        alias = self.destination / "20000103T000000.000000Z"
        alias.symlink_to(unowned, target_is_directory=True)
        third = self.create("--keep", 2)
        self.assertFalse(first.exists())
        self.assertEqual(set(self.destination.iterdir()), {
            second, third, unowned, unmanaged_extra, alias,
        })
        for folder in (second, third):
            self.assertEqual(self.cli("--verify", folder).returncode, 0)

    def test_failed_creation_keeps_previous_backup_and_removes_staging(self):
        existing = self.create("--keep", 1)
        source = self.root / "source"
        source.mkdir()
        os.mkfifo(source / "special")
        self.set_sources(self.sqlite_item, {
            "name": "example-profile", "kind": "directory", "path": str(source),
        })
        result = self.cli("--manifest", self.manifest, "--destination", self.destination, "--keep", 1)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(set(self.destination.iterdir()), {existing})
        self.assertEqual(self.cli("--verify", existing).returncode, 0)

    def test_refuses_symlink_source_components_and_destination_inside_source(self):
        source = self.root / "real"
        (source / "nested").mkdir(parents=True)
        alias = self.root / "alias"
        alias.symlink_to(source, target_is_directory=True)
        for origin in (alias, alias / "nested"):
            with self.subTest(origin=origin.name):
                self.set_sources({"name": "example", "kind": "directory", "path": str(origin)})
                result = self.cli("--manifest", self.manifest, "--destination", self.destination)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.destination.exists())
        contained = source / "backups"
        self.set_sources({"name": "example", "kind": "directory", "path": str(source)})
        result = self.cli("--manifest", self.manifest, "--destination", contained)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(contained.exists())

    def test_verify_fails_on_same_size_hash_mismatch(self):
        folder = self.create()
        manifest = self.read_manifest(folder)
        manifest["items"][0]["sha256"] = "0" * 64
        (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        result = self.cli("--verify", folder)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SHA-256 divergente", result.stderr)
        self.assertEqual(list(self.root.glob("doers-restore-*")), [])

    def test_verify_fails_on_corrupt_sqlite_even_with_matching_hash(self):
        folder = self.create()
        filename = "example-db.sqlite"
        with closing(sqlite3.connect(folder / filename)) as db:
            page_size = db.execute("PRAGMA page_size").fetchone()[0]
        with (folder / filename).open("r+b") as output:
            output.seek(page_size)
            output.write(bytes(page_size))
        self.set_artifact_hash(folder, filename)
        result = self.cli("--verify", folder)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("example-db.sqlite", result.stderr)

    def test_verify_fails_on_corrupt_gzip_even_with_matching_hash(self):
        source = self.root / "directory"
        source.mkdir()
        (source / "message.txt").write_text("fixture archive", encoding="utf-8")
        self.set_sources({"name": "example", "kind": "directory", "path": str(source)})
        folder = self.create()
        archive = folder / "example.tar.gz"
        with archive.open("r+b") as output:
            output.truncate(archive.stat().st_size - 4)
        self.set_artifact_hash(folder, archive.name)
        result = self.cli("--verify", folder)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(archive.name, result.stderr)

    def test_verify_fails_on_malformed_tar_header_after_a_valid_member(self):
        source = self.root / "directory"
        source.mkdir()
        (source / "first.txt").touch()
        (source / "second.txt").touch()
        self.set_sources({"name": "example", "kind": "directory", "path": str(source)})
        folder = self.create()
        archive = folder / "example.tar.gz"
        with tarfile.open(archive, "r:gz") as original:
            second_header = original.getmember("second.txt").offset
        tar_data = bytearray(gzip.decompress(archive.read_bytes()))
        tar_data[second_header] = ord("x")
        archive.write_bytes(gzip.compress(tar_data))
        self.set_artifact_hash(folder, archive.name)
        result = self.cli("--verify", folder)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("fim do tar inválido", result.stderr)

    def test_verify_rejects_tar_paths_outside_the_restore_directory(self):
        source = self.root / "directory"
        source.mkdir()
        self.set_sources({"name": "example", "kind": "directory", "path": str(source)})
        folder = self.create()
        archive = folder / "example.tar.gz"
        with tarfile.open(archive, "w:gz") as output:
            member = tarfile.TarInfo("../outside.txt")
            member.size = 1
            output.addfile(member, io.BytesIO(b"x"))
        self.set_artifact_hash(folder, archive.name)
        result = self.cli("--verify", folder)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("entrada insegura no tar", result.stderr)
        self.assertNotIn("outside.txt", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()


class SqliteAutoAndPlanTest(BackupFixture):
    def make_home(self):
        home = self.root / "hermes-home"
        (home / "state").mkdir(parents=True)
        (home / "notes.txt").write_text("fixture-note", encoding="utf-8")
        live = home / "state" / "sessions.db"
        db = sqlite3.connect(live)
        db.execute("PRAGMA journal_mode=WAL")
        with db:
            db.execute("CREATE TABLE turns (value TEXT NOT NULL)")
            db.execute("INSERT INTO turns VALUES ('fixture-wal-content')")
        # Keep the connection open so the committed row stays in the -wal sidecar.
        self.addCleanup(db.close)
        self.assertTrue((home / "state" / "sessions.db-wal").exists())
        return home

    def test_sqlite_inside_directory_is_copied_online_without_sidecars(self):
        home = self.make_home()
        self.set_sources({"name": "home", "kind": "directory", "path": str(home), "sqlite": "auto"})
        folder = self.create()
        with tarfile.open(folder / "home.tar.gz") as archive:
            names = set(archive.getnames())
            self.assertIn("state/sessions.db", names)
            self.assertFalse(any(name.endswith(("-wal", "-shm")) for name in names))
            extracted = self.root / "extracted"
            archive.extractall(extracted, filter="data")
        with closing(sqlite3.connect(extracted / "state" / "sessions.db")) as copy:
            self.assertEqual(copy.execute("SELECT value FROM turns").fetchall(), [("fixture-wal-content",)])
            self.assertEqual(copy.execute("PRAGMA journal_mode").fetchone(), ("delete",))
        result = self.cli("--verify", folder)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('sqlite ok "state/sessions.db"', result.stdout)
        self.assertEqual(sorted(os.listdir(folder)), ["home.tar.gz", "manifest.json"])

    def test_without_sqlite_auto_the_live_file_is_archived_as_is(self):
        home = self.make_home()
        self.set_sources({"name": "home", "kind": "directory", "path": str(home)})
        folder = self.create()
        with tarfile.open(folder / "home.tar.gz") as archive:
            self.assertIn("state/sessions.db-wal", archive.getnames())

    def test_verify_rejects_a_corrupt_sqlite_inside_a_tar(self):
        home = self.make_home()
        self.set_sources({"name": "home", "kind": "directory", "path": str(home), "sqlite": "auto"})
        folder = self.create()
        rebuilt = self.root / "rebuilt.tar.gz"
        with tarfile.open(folder / "home.tar.gz") as source, tarfile.open(rebuilt, "w:gz") as target:
            for member in source.getmembers():
                data = source.extractfile(member).read() if member.isfile() else None
                if member.name == "state/sessions.db":
                    data = backup.SQLITE_HEADER + b"\0" * (len(data) - len(backup.SQLITE_HEADER))
                    member.size = len(data)
                target.addfile(member, io.BytesIO(data) if data is not None else None)
        shutil.copyfile(rebuilt, folder / "home.tar.gz")
        self.set_artifact_hash(folder, "home.tar.gz")
        result = self.cli("--verify", folder)
        self.assertEqual(result.returncode, 1)
        self.assertIn("home.tar.gz", result.stderr)

    def test_plan_reports_sizes_and_sqlite_without_writing(self):
        home = self.make_home()
        self.set_sources(self.sqlite_item,
                         {"name": "home", "kind": "directory", "path": str(home), "sqlite": "auto",
                          "exclude": ["notes.txt"]})
        result = self.cli("--plan", "--manifest", self.manifest)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        home_item = report["sources"][1]
        self.assertEqual(home_item["sqlite"], ["state/sessions.db"])
        self.assertEqual(home_item["files"], 1)
        self.assertFalse(self.destination.exists())

    def test_plan_flags_special_files(self):
        home = self.make_home()
        os.mkfifo(home / "pipe")
        self.set_sources({"name": "home", "kind": "directory", "path": str(home)})
        result = self.cli("--plan", "--manifest", self.manifest)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["sources"][0]["special"], ["pipe"])

    def test_manifest_rejects_unknown_fields_and_sqlite_option_on_databases(self):
        for item in ({**self.sqlite_item, "sqlite": "auto"},
                     {"name": "home", "kind": "directory", "path": str(self.root), "sqlite": "yes"},
                     {**self.sqlite_item, "unexpected": True}):
            self.set_sources(item)
            result = self.cli("--manifest", self.manifest, "--destination", self.destination)
            self.assertEqual(result.returncode, 1, item)


class SidecarOwnershipTest(BackupFixture):
    def test_sidecars_created_while_reading_get_the_database_owner_and_mode(self):
        database = self.root / "closed-wal.db"
        with closing(sqlite3.connect(database)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            with db:
                db.execute("CREATE TABLE t (v TEXT)")
        database.chmod(0o640)
        for suffix in ("-wal", "-shm"):
            database.with_name(database.name + suffix).unlink(missing_ok=True)
        output = self.root / "copy.sqlite"
        with patch.object(backup.os, "chown") as chown:
            backup.backup_sqlite(database, output)
        for suffix in ("-wal", "-shm"):
            sidecar = database.with_name(database.name + suffix)
            if sidecar.exists():
                self.assertEqual(stat.S_IMODE(sidecar.stat().st_mode), 0o640)
        chown.assert_not_called()  # same owner here; root would hand them back


class VerifyLatestTest(BackupFixture):
    def test_verify_latest_checks_the_newest_backup(self):
        self.create()
        newest = self.create()
        result = self.cli("--verify-latest", self.destination)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"verificando {newest.name}", result.stdout)
        (newest / "example-db.sqlite").write_bytes(b"broken")
        self.assertEqual(self.cli("--verify-latest", self.destination).returncode, 1)

    def test_verify_latest_without_backups_fails(self):
        self.destination.mkdir(mode=0o700)
        self.assertEqual(self.cli("--verify-latest", self.destination).returncode, 1)


class PublishStatusTest(BackupFixture):
    def test_only_recent_manifests_are_published_world_readable(self):
        folders = [self.create() for _ in range(4)]
        status = self.root / "status"
        result = self.cli("--publish-status", self.destination, status)
        self.assertEqual(result.returncode, 0, result.stderr)
        published = sorted(os.listdir(status))
        self.assertEqual(published, sorted(folder.name for folder in folders[1:]))
        for name in published:
            self.assertEqual(os.listdir(status / name), ["manifest.json"])
            self.assertEqual(stat.S_IMODE((status / name / "manifest.json").stat().st_mode), 0o644)
        self.assertEqual(stat.S_IMODE(status.stat().st_mode), 0o755)
        # Older entries disappear on the next publication.
        shutil.rmtree(folders[3])
        self.assertEqual(self.cli("--publish-status", self.destination, status).returncode, 0)
        self.assertNotIn(folders[3].name, os.listdir(status))
