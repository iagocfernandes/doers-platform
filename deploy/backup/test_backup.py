from contextlib import closing
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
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


class BackupTest(unittest.TestCase):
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
                self.assertEqual(list(self.destination.iterdir()), [])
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
