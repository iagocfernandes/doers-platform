from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest

from release_manifest import (
    MAX_RELEASE_SIZE,
    PROTOCOL_PATH,
    ReleaseError,
    build,
    dump,
    files_from_git,
    files_from_tree,
    load,
    run_git,
    validate,
)


SCRIPT_DIR = Path(__file__).resolve().parent
PANEL_IMAGE = "ghcr.io/doers/platform-panel@sha256:" + "a" * 64
NOW = datetime(2026, 12, 9, 12, 34, 56, 123, tzinfo=timezone(timedelta(hours=-3)))


class ReleaseManifestTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        self.repo = self.workspace / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "--template=", "--object-format=sha1")
        self.write_source(PROTOCOL_PATH, b'raise RuntimeError("never execute source")\nCONTROL_PROTOCOL = 2\n')
        self.write_source("backend/space\ttab\n漢.txt", b"source filename with whitespace")
        self.write_source("deploy/panel.service", b"[Service]\n")
        self.write_source("dist/index.html", b"<!doctype html>\n")
        self.write_source("dist/vendor/asset.bin", b"\x00\xff\r\n")
        self.write_source("outside.txt", b"outside the release")
        self.commit = self.commit_tree()
        self.export = self.workspace / "export"
        self.export.mkdir()
        self.release = self.workspace / "release.json"

    def git(self, *args):
        return run_git([
            "git", "-C", str(self.repo),
            "-c", "core.hooksPath=/dev/null",
            "-c", "core.autocrlf=false",
            "-c", "core.attributesFile=/dev/null",
            "-c", "commit.gpgsign=false",
            "-c", "user.name=Fixture",
            "-c", "user.email=fixture@example.invalid",
            *args,
        ])

    def write_source(self, name, content):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def commit_tree(self):
        self.git("add", "--all")
        self.git("commit", "-qm", "release fixture")
        return self.git("rev-parse", "HEAD").decode("ascii").strip()

    def archive(self):
        content = self.git("archive", self.commit, "backend", "dist", "deploy")
        with tarfile.open(fileobj=io.BytesIO(content)) as archive:
            archive.extractall(self.export, filter="data")

    def manifest(self, *, commit=None, panel_image=PANEL_IMAGE):
        return build(self.repo, commit or self.commit, panel_image, run_git, NOW)

    def cli(self, script, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT_DIR / script), *map(str, args)],
            capture_output=True, text=True, check=False,
        )

    def verify(self):
        return self.cli("verify_release.py", "--release", self.release, "--tree", self.export)

    def build_cli(self):
        return self.cli(
            "build_release.py", "--repo", self.repo, "--commit", self.commit,
            "--panel-image", PANEL_IMAGE, "--output", self.release,
        )

    def test_matches_git_archive(self):
        self.archive()
        data = self.manifest()
        self.assertEqual(files_from_git(self.repo, self.commit, run_git), files_from_tree(self.export))
        self.assertEqual(data["files"], files_from_tree(self.export))
        self.assertNotIn("outside.txt", data["files"])
        self.assertEqual(data["control_protocol"], 2)
        self.release.write_text(dump(data), encoding="utf-8")
        result = self.verify()
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, f"RELEASE_OK {self.commit}\n", ""))

    def test_export_rejects_changed_extra_and_missing_files(self):
        self.archive()
        self.release.write_text(dump(self.manifest()), encoding="utf-8")
        exported = self.export / "dist/index.html"
        original = exported.read_bytes()
        extra = self.export / "dist/extra.txt"
        for mutation in ("changed", "extra", "missing"):
            with self.subTest(mutation=mutation):
                if mutation == "changed":
                    exported.write_bytes(b"modified")
                elif mutation == "extra":
                    extra.touch()
                else:
                    exported.unlink()
                result = self.verify()
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, "", "TREE_FILES_MISMATCH\n"))
                exported.write_bytes(original)
                extra.unlink(missing_ok=True)

    def test_export_rejects_extra_file_at_root(self):
        self.archive()
        (self.export / "extra.txt").touch()
        with self.assertRaisesRegex(ReleaseError, "TREE_UNEXPECTED_ENTRY"):
            files_from_tree(self.export)

    def test_rejects_symlink_and_submodule_in_commit(self):
        link = self.repo / "deploy/link"
        link.symlink_to("panel.service")
        with self.assertRaisesRegex(ReleaseError, "GIT_FILE_TYPE"):
            self.manifest(commit=self.commit_tree())
        link.unlink()
        self.git("add", "--all")
        self.git("update-index", "--add", "--cacheinfo", f"160000,{self.commit},dist/module")
        self.git("commit", "-qm", "fixture Git link")
        submodule_commit = self.git("rev-parse", "HEAD").decode("ascii").strip()
        with self.assertRaisesRegex(ReleaseError, "GIT_FILE_TYPE"):
            self.manifest(commit=submodule_commit)

    def test_rejects_tree_object_as_commit(self):
        tree = self.git("rev-parse", "HEAD^{tree}").decode("ascii").strip()
        with self.assertRaisesRegex(ReleaseError, "RELEASE_COMMIT"):
            self.manifest(commit=tree)

    def test_export_rejects_links_and_special_files(self):
        self.archive()
        directory = self.export / "dist"
        symlink = directory / "symlink"
        symlink.symlink_to("vendor", target_is_directory=True)
        with self.assertRaisesRegex(ReleaseError, "TREE_FILE_TYPE"):
            files_from_tree(self.export)
        symlink.unlink()

        hardlink = directory / "hardlink"
        os.link(directory / "index.html", hardlink)
        with self.assertRaisesRegex(ReleaseError, "TREE_FILE_TYPE"):
            files_from_tree(self.export)
        hardlink.unlink()

        os.mkfifo(directory / "fifo")
        with self.assertRaisesRegex(ReleaseError, "TREE_FILE_TYPE"):
            files_from_tree(self.export)

    def test_export_rejects_symlink_root(self):
        self.archive()
        link = self.workspace / "linked_export"
        link.symlink_to(self.export, target_is_directory=True)
        with self.assertRaisesRegex(ReleaseError, "TREE_READ_ERROR"):
            files_from_tree(f"{link}/")

    def test_rejects_missing_or_invalid_protocol_in_commit(self):
        for source in (b"OTHER = 1", b"CONTROL_PROTOCOL = '1'", b"CONTROL_PROTOCOL = True",
                       b"CONTROL_PROTOCOL = 1 + 2", b"CONTROL_PROTOCOL = 0", b"CONTROL_PROTOCOL ="):
            with self.subTest(source=source):
                self.write_source(PROTOCOL_PATH, source)
                with self.assertRaisesRegex(ReleaseError, "CONTROL_PROTOCOL"):
                    self.manifest(commit=self.commit_tree())
        (self.repo / PROTOCOL_PATH).unlink()
        with self.assertRaisesRegex(ReleaseError, "CONTROL_PROTOCOL"):
            self.manifest(commit=self.commit_tree())

    def test_verify_rejects_protocol_mismatch_with_matching_hashes(self):
        self.archive()
        data = self.manifest()
        data["control_protocol"] = 1
        self.release.write_text(dump(data), encoding="utf-8")
        result = self.verify()
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, "", "CONTROL_PROTOCOL\n"))

    def test_rejects_images_without_valid_digest(self):
        for image in ("ghcr.io/doers/panel:latest", "ghcr.io/doers/panel@sha256:1234",
                      "example.invalid/doers/panel@sha256:" + "a" * 64):
            with self.subTest(image=image), self.assertRaisesRegex(ReleaseError, "RELEASE_IMAGE"):
                self.manifest(panel_image=image)

    def test_validates_exact_schema_and_canonical_values(self):
        data = self.manifest()
        for field, value, code in (
            ("extra", None, "RELEASE_FORMAT"),
            ("format", "doers-release-v2", "RELEASE_FORMAT"),
            ("commit", "A" * 40, "RELEASE_COMMIT"),
            ("created_at", "2026-02-29T12:34:56Z", "RELEASE_TIMESTAMP"),
            ("created_at", "2026-12-09T12:34:56+00:00", "RELEASE_TIMESTAMP"),
            ("control_protocol", True, "CONTROL_PROTOCOL"),
            ("files", {"backend/../file": "a" * 64}, "RELEASE_PATH"),
            ("files", {"/backend/file": "a" * 64}, "RELEASE_PATH"),
            ("files", {"backend/file": "b" * 63}, "RELEASE_DIGEST"),
        ):
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ReleaseError, code):
                validate({**data, field: value})

    def test_manifest_loader_rejects_symlinks_large_files_and_duplicate_keys(self):
        content = dump(self.manifest())
        self.release.write_text(content, encoding="utf-8")
        link = self.workspace / "release-link.json"
        link.symlink_to(self.release)
        with self.assertRaisesRegex(ReleaseError, "RELEASE_FILE"):
            load(link)
        self.release.write_text(content.replace('"files": {', '"files": {}, "files": {', 1), encoding="utf-8")
        with self.assertRaisesRegex(ReleaseError, "RELEASE_JSON"):
            load(self.release)
        with self.release.open("wb") as stream:
            stream.truncate(MAX_RELEASE_SIZE + 1)
        with self.assertRaisesRegex(ReleaseError, "RELEASE_SIZE"):
            load(self.release)

    def test_deterministic_json_uses_committed_bytes(self):
        first = self.manifest()
        self.write_source(PROTOCOL_PATH, b"CONTROL_PROTOCOL = 999\n")
        self.write_source("deploy/untracked.txt", b"uncommitted")
        second = self.manifest()
        self.assertEqual(first["created_at"], "2026-12-09T15:34:56Z")
        self.assertEqual(list(first["files"]), sorted(first["files"]))
        reordered = {**second, "files": dict(reversed(list(second["files"].items())))}
        self.assertEqual(dump(first), dump(reordered))
        self.assertEqual(dump(first), json.dumps(first, sort_keys=True, indent=2) + "\n")

    def test_builder_writes_mode_0644_and_preserves_existing_output(self):
        result = self.build_cli()
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertEqual(stat.S_IMODE(self.release.stat().st_mode), 0o644)
        self.assertEqual(load(self.release)["files"], self.manifest()["files"])
        content = self.release.read_bytes()
        result = self.build_cli()
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, "", "RELEASE_OUTPUT_EXISTS\n"))
        self.assertEqual(self.release.read_bytes(), content)
        self.assertEqual(list(self.workspace.glob(".release-*")), [])

    def test_builder_refuses_dangling_output_symlink(self):
        target = self.workspace / "missing.json"
        self.release.symlink_to(target)
        result = self.build_cli()
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, "", "RELEASE_OUTPUT_EXISTS\n"))
        self.assertTrue(self.release.is_symlink())
        self.assertFalse(target.exists())

    def test_verifier_prints_short_error_for_invalid_arguments(self):
        result = self.cli("verify_release.py", "--release", self.release)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (2, "", "RELEASE_ARGUMENTS\n"))


if __name__ == "__main__":
    unittest.main()
