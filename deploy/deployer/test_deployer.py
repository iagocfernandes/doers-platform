from __future__ import annotations

from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import deployer as deployer_module
from deployer import Config, Deployer, Rejected, Runner


COMMIT_OLD = "1" * 40
COMMIT_NEW = "2" * 40
COMMIT_NEXT = "3" * 40
IMAGE_REPOSITORY = "ghcr.io/example/doers"
OLD_IMAGE = IMAGE_REPOSITORY + "@sha256:" + "a" * 64
NEW_IMAGE = IMAGE_REPOSITORY + "@sha256:" + "b" * 64
NEXT_IMAGE = IMAGE_REPOSITORY + "@sha256:" + "c" * 64
TERMINAL_RUN_STATES = ("completed", "failed", "cancelled", "interrupted")
TERMINAL_WORK_STATES = TERMINAL_RUN_STATES + ("superseded",)


def protocol_source(version: int) -> bytes:
    return f"CONTROL_PROTOCOL = {version}\n".encode()


def archive_files(protocol: int) -> dict[str, bytes]:
    return {
        "backend/app.py": b"APP = 'fixture'\n",
        "backend/service_protocol.py": protocol_source(protocol),
        "deploy/compose.platform.yml": b"services: {}\n",
        "dist/live.js": b"globalThis.fixture = true;\n",
    }


def file_manifest(files: dict[str, bytes]) -> dict[str, str]:
    return {
        name: hashlib.sha256(payload).hexdigest()
        for name, payload in sorted(files.items())
    }


def tar_bytes(files: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as archive:
        for name, payload in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.mode = 0o644
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    return output.getvalue()


class FakeRunner(Runner):
    """Runner deterministico: nenhum comando, relogio ou HTTP sai da fixture."""

    def __init__(self, config: Config):
        self.config = config
        self.archives: dict[str, dict[str, bytes]] = {}
        self.branch_commits: set[str] = set()
        self.git_object_types: dict[str, str] = {}
        self.image_revisions: dict[str, str] = {}
        self.failed_protocols: set[int] = set()
        self.calls: list[tuple[str, ...]] = []
        self.http_calls: list[tuple[str, str | None, float]] = []
        self.clock = 0.0
        self.protected_observations: dict[str, list[tuple[str, int]]] = {}
        self.failed_restarts: set[str] = set()
        self.failed_compose_ups = 0

    def add_release(
        self,
        commit: str,
        image: str,
        *,
        protocol: int,
        in_branch: bool = True,
    ) -> dict[str, bytes]:
        files = archive_files(protocol)
        self.archives[commit] = files
        self.git_object_types[commit] = "commit"
        self.image_revisions[image] = commit
        if in_branch:
            self.branch_commits.add(commit)
        return files

    def run(self, args, *, timeout=60, output=None):
        argv = tuple(map(str, args))
        self.calls.append(argv)

        if argv[:1] == ("git",) and "fetch" in argv:
            result = b""
        elif argv[:1] == ("git",) and "merge-base" in argv:
            commit = argv[argv.index("--is-ancestor") + 1]
            if commit not in self.branch_commits:
                raise subprocess.CalledProcessError(1, argv)
            result = b""
        elif argv[:1] == ("git",) and "cat-file" in argv:
            commit = argv[-1]
            result = (self.git_object_types.get(commit, "missing") + "\n").encode()
        elif argv[:1] == ("git",) and "ls-tree" in argv:
            marker = argv.index("--full-tree") + 1
            commit = argv[marker]
            files = self.archives[commit]
            records = []
            for name, payload in sorted(files.items()):
                git_object = hashlib.sha1(
                    f"blob {len(payload)}\0".encode() + payload
                ).hexdigest()
                records.append(f"100644 blob {git_object}\t{name}".encode())
            result = b"\0".join(records) + b"\0"
        elif argv[:1] == ("git",) and "archive" in argv:
            archive_index = argv.index("archive")
            commit = next(
                value
                for value in argv[archive_index + 1 :]
                if not value.startswith("-") and value not in {"tar"}
            )
            result = tar_bytes(self.archives[commit])
        elif argv[:2] == ("docker", "pull"):
            if argv[2] not in self.image_revisions:
                raise subprocess.CalledProcessError(1, argv)
            result = b"pulled\n"
        elif argv[:3] == ("docker", "image", "inspect"):
            image = argv[-1]
            result = (self.image_revisions.get(image, "") + "\n").encode()
        elif argv[:2] == ("systemctl", "show"):
            unit = argv[-1]
            observations = self.protected_observations.get(unit)
            if observations:
                active, pid = observations.pop(0)
            else:
                active, pid = "active", 123
            result = f"Id={unit}\nActiveState={active}\nMainPID={pid}\n".encode()
        elif argv[:2] == ("systemctl", "restart"):
            unit = argv[-1]
            if unit in self.failed_restarts:
                raise subprocess.CalledProcessError(1, argv)
            result = b""
        elif argv[:2] == ("docker", "compose") and "up" in argv:
            if self.failed_compose_ups:
                self.failed_compose_ups -= 1
                raise subprocess.CalledProcessError(1, argv)
            result = b""
        else:
            raise AssertionError(f"comando inesperado: {argv!r}")

        if output is not None:
            output.write(result)
            return b""
        return result

    def get_json(self, url, host_header, *, timeout):
        self.http_calls.append((url, host_header, timeout))
        protocol = self._current_protocol()
        if protocol in self.failed_protocols:
            return 503, {"status": "unavailable"}
        return 200, {
            "control_protocol": {
                "compatible": True,
                "expected": protocol,
                "actual": protocol,
            }
        }

    def monotonic(self):
        return self.clock

    def sleep(self, seconds):
        self.clock += seconds

    def now(self):
        return datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)

    def _current_protocol(self) -> int:
        source = Path(self.config.platform_root) / "app/backend/service_protocol.py"
        namespace: dict[str, object] = {}
        exec(source.read_text(encoding="utf-8"), {"__builtins__": {}}, namespace)
        return int(namespace["CONTROL_PROTOCOL"])


class DeployerTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.platform_root = self.root / "platform"
        self.state_root = self.platform_root / "deployer"
        self.requests = self.state_root / "requests"
        self.private = self.state_root / "private"
        self.releases = self.platform_root / "releases"
        self.mirror = self.state_root / "mirror.git"
        for path, mode in (
            (self.platform_root, 0o755),
            (self.state_root, 0o700),
            (self.requests, 0o770),
            (self.private, 0o700),
            (self.releases, 0o755),
            (self.mirror, 0o700),
        ):
            path.mkdir(parents=True, exist_ok=True)
            path.chmod(mode)

        self.old_release = self.releases / COMMIT_OLD
        (self.old_release / "backend").mkdir(parents=True)
        (self.old_release / "backend/service_protocol.py").write_bytes(protocol_source(1))
        self.app = self.platform_root / "app"
        self.app.symlink_to(self.old_release, target_is_directory=True)

        self.compose = self.platform_root / "compose.yml"
        self.compose.write_text(
            "services:\n"
            "  panel:\n"
            f"    image: {OLD_IMAGE}\n"
            "    restart: unless-stopped\n",
            encoding="utf-8",
        )
        self.compose.chmod(0o644)
        self.office_db = self.platform_root / "office.sqlite"
        with closing(sqlite3.connect(self.office_db)) as database:
            database.execute("CREATE TABLE office_runs (status TEXT NOT NULL)")
            database.execute("CREATE TABLE office_work_executions (state TEXT NOT NULL)")

        self.config = Config(
            platform_root=self.platform_root,
            git_mirror=self.mirror,
            branch="main",
            image_repository=IMAGE_REPOSITORY,
            compose_file=self.compose,
            compose_service="panel",
            services=("doers-control.service", "doers-office.service"),
            protected_services=("steve-gateway.service",),
            health_url="https://health.invalid/api/health",
            health_host_header="doers.example.invalid",
            office_db=self.office_db,
            keep_releases=2,
        )
        self.runner = FakeRunner(self.config)
        self.files = self.runner.add_release(
            COMMIT_NEW, NEW_IMAGE, protocol=2
        )

    def process(self):
        with (
            patch.object(deployer_module, "ROOT_UID", os.getuid()),
            patch.object(deployer_module, "ROOT_GID", os.getgid()),
        ):
            return Deployer(self.config, self.runner).process()

    def write_request(
        self,
        *,
        commit: str = COMMIT_NEW,
        image: str = NEW_IMAGE,
        protocol: int = 2,
        files: dict[str, str] | None = None,
        path: Path | None = None,
        extra: dict[str, object] | None = None,
    ) -> Path:
        release = {
            "format": "doers-release-v1",
            "commit": commit,
            "created_at": "2026-12-09T12:00:00Z",
            "control_protocol": protocol,
            "panel_image": image,
            "files": file_manifest(self.runner.archives[commit]) if files is None else files,
        }
        if extra:
            release.update(extra)
        destination = path or self.requests / f"{commit}.json"
        destination.write_text(
            json.dumps(release, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )
        return destination

    def status(self):
        return json.loads((self.state_root / "status.json").read_text(encoding="utf-8"))

    def assert_rejected(self, reason: str, *, app_unchanged: bool = True):
        result = self.process()
        self.assertIsNotNone(result)
        self.assertEqual(result["state"], "rejected")
        self.assertEqual(result["reason"], reason)
        self.assertEqual(self.status(), result)
        if app_unchanged:
            self.assertEqual(self.app.resolve(), self.old_release.resolve())
        self.assertNotIn(("systemctl", "restart", "--", "doers-control.service"), self.runner.calls)
        return result

    def restart_calls(self):
        return [call for call in self.runner.calls if call[:2] == ("systemctl", "restart")]

    def compose_up_calls(self):
        return [
            call
            for call in self.runner.calls
            if call[:2] == ("docker", "compose") and "up" in call
        ]

    def test_publishes_verified_release(self):
        self.write_request()

        result = self.process()

        self.assertEqual(result["state"], "published")
        self.assertEqual(result["commit"], COMMIT_NEW)
        self.assertEqual(result["previous_commit"], COMMIT_OLD)
        self.assertEqual(result["panel_image"], NEW_IMAGE)
        self.assertEqual(self.app.resolve(), (self.releases / COMMIT_NEW).resolve())
        self.assertIn(f"    image: {NEW_IMAGE}\n", self.compose.read_text(encoding="utf-8"))
        self.assertEqual(
            [call[-1] for call in self.restart_calls()],
            ["doers-control.service", "doers-office.service"],
        )
        self.assertEqual(len(self.compose_up_calls()), 1)
        self.assertNotIn("steve-gateway.service", [call[-1] for call in self.restart_calls()])
        self.assertEqual(self.status(), result)
        self.assertFalse((self.requests / f"{COMMIT_NEW}.json").exists())

    def test_rejects_commit_outside_configured_branch(self):
        self.runner.branch_commits.remove(COMMIT_NEW)
        self.write_request()
        self.assert_rejected("commit_outside_branch")
        self.assertFalse(any(call[:2] == ("docker", "pull") for call in self.runner.calls))

    def test_rejects_divergent_file_manifest(self):
        manifest = file_manifest(self.files)
        manifest["backend/app.py"] = "0" * 64
        self.write_request(files=manifest)
        self.assert_rejected("files_mismatch")

    def test_rejects_divergent_control_protocol(self):
        self.write_request(protocol=99)
        self.assert_rejected("protocol_mismatch")

    def test_rejects_image_without_digest(self):
        self.write_request(image=IMAGE_REPOSITORY + ":latest")
        self.assert_rejected("invalid_release")

    def test_rejects_image_from_another_repository(self):
        image = "ghcr.io/other/doers@sha256:" + "b" * 64
        self.write_request(image=image)
        self.assert_rejected("image_repository_mismatch")

    def test_rejects_image_with_wrong_revision_label(self):
        self.runner.image_revisions[NEW_IMAGE] = COMMIT_OLD
        self.write_request()
        self.assert_rejected("image_revision_mismatch")

    def prepare_steve_databases(self):
        path = Path(__file__).parent / "configs/doers-vps-steve-container.json"
        configured = Path(json.loads(path.read_text())["office_db"])
        self.config = replace(self.config, office_db=self.root / configured.relative_to("/srv/doers"))
        legacy = self.root / "platform/office/actions.sqlite"
        tenant = self.root / "tenants/doers/state/office.sqlite"
        for target in (legacy, tenant):
            target.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.office_db)) as source, closing(sqlite3.connect(target)) as db:
                source.backup(db)
        self.assertFalse(deployer_module.office_busy(legacy))
        return tenant

    def test_busy_steve_tenant_blocks_deploy_despite_idle_legacy_db(self):
        tenant = self.prepare_steve_databases()
        with closing(sqlite3.connect(tenant)) as db, db:
            db.execute("INSERT INTO office_work_executions VALUES ('running')")
        self.write_request()

        result = self.process()

        self.assertEqual(result["state"], "idle")
        self.assertEqual(result["reason"], "busy_retry")
        self.assertEqual(self.app.resolve(), self.old_release.resolve())
        self.assertEqual(self.restart_calls(), [])

    def test_steve_tenant_read_failure_blocks_deploy_despite_idle_legacy_db(self):
        tenant = self.prepare_steve_databases()
        with closing(sqlite3.connect(tenant)) as db:
            db.execute("DROP TABLE office_work_executions")
        self.write_request()

        self.assert_rejected("office_db_unavailable")
        self.assertEqual(self.restart_calls(), [])

    def test_office_busy_keeps_private_pending_request_and_changes_nothing(self):
        with closing(sqlite3.connect(self.office_db)) as database:
            with database:
                database.execute("INSERT INTO office_runs VALUES ('running')")
        self.write_request()

        result = self.process()

        self.assertEqual(result["state"], "idle")
        self.assertEqual(result["reason"], "busy_retry")
        pending = self.private / "pending" / f"{COMMIT_NEW}.json"
        self.assertTrue(pending.is_file())
        self.assertFalse((self.requests / f"{COMMIT_NEW}.json").exists())
        self.assertEqual(self.app.resolve(), self.old_release.resolve())
        self.assertEqual(self.restart_calls(), [])

        with closing(sqlite3.connect(self.office_db)) as database:
            with database:
                database.execute(
                    "UPDATE office_runs SET status=?",
                    (TERMINAL_RUN_STATES[0],),
                )
        retried = self.process()
        self.assertEqual(retried["state"], "published")
        self.assertFalse(pending.exists())

    def test_health_failure_rolls_back_app_image_and_services(self):
        original = (
            f'services:\n  panel:\n    image: "{OLD_IMAGE}" # rollback fixture\n'
            '    restart: unless-stopped\n  sidecar:\n    image: fixture:latest\n'
        )
        self.compose.write_text(original, encoding="utf-8")
        self.runner.failed_protocols.add(2)
        self.write_request()

        result = self.process()

        self.assertEqual(result["state"], "rolled_back")
        self.assertEqual(result["reason"], "healthcheck_failed")
        self.assertEqual(self.app.resolve(), self.old_release.resolve())
        self.assertEqual(self.compose.read_text(encoding="utf-8"), original)
        self.assertEqual(self.runner.clock, 90)
        self.assertEqual(
            [call[-1] for call in self.restart_calls()],
            [
                "doers-control.service",
                "doers-office.service",
                "doers-control.service",
                "doers-office.service",
            ],
        )
        self.assertEqual(len(self.compose_up_calls()), 2)

    def test_work_started_after_switch_blocks_rollback_restarts(self):
        self.runner.failed_protocols.add(2)
        self.write_request()
        with patch.object(deployer_module, "office_busy", side_effect=(False, False, True)):
            result = self.process()

        self.assertEqual(result["state"], "failed_needs_operator")
        self.assertEqual(result["reason"], "healthcheck_failed")
        self.assertEqual(self.app.resolve(), self.releases / COMMIT_NEW)
        self.assertEqual(len(self.restart_calls()), 2)
        self.assertEqual(len(self.compose_up_calls()), 1)

    def test_failed_rollback_blocks_until_trusted_ack(self):
        self.runner.failed_protocols.update((1, 2))
        self.write_request()
        failed = self.process()
        self.assertEqual(failed["state"], "failed_needs_operator")

        next_files = self.runner.add_release(
            COMMIT_NEXT, NEXT_IMAGE, protocol=3
        )
        self.write_request(
            commit=COMMIT_NEXT,
            image=NEXT_IMAGE,
            protocol=3,
            files=file_manifest(next_files),
        )
        calls_before = list(self.runner.calls)
        blocked = self.process()
        self.assertIsNone(blocked)
        self.assertEqual(self.status(), failed)
        self.assertEqual(self.runner.calls, calls_before)

        ack = self.state_root / f"ack-{COMMIT_NEW}"
        ack.write_text("acknowledged by fixture operator\n", encoding="utf-8")
        ack.chmod(0o600)
        self.runner.failed_protocols.clear()
        resumed = self.process()
        self.assertEqual(resumed["state"], "published")
        self.assertEqual(resumed["commit"], COMMIT_NEXT)
        self.assertFalse(ack.exists())

    def test_interrupted_running_status_persists_operator_block(self):
        interrupted = {
            "format": "doers-deployer-status-v1",
            "state": "running",
            "commit": COMMIT_NEW,
            "previous_commit": COMMIT_OLD,
            "panel_image": NEW_IMAGE,
            "reason": None,
            "updated_at": "2026-12-09T11:59:00Z",
        }
        (self.state_root / "status.json").write_text(
            json.dumps(interrupted), encoding="utf-8"
        )

        recovered = self.process()

        self.assertIsNone(recovered)
        blocked = self.status()
        self.assertEqual(blocked["state"], "failed_needs_operator")
        self.assertEqual(blocked["reason"], "interrupted_deploy")
        self.assertIsNone(self.process())
        self.assertEqual(self.status(), blocked)
        self.assertEqual(self.runner.calls, [])

    def test_protected_service_pid_change_rolls_back_without_restarting_it(self):
        self.runner.protected_observations["steve-gateway.service"] = [
            ("active", 123),
            ("active", 123),
            ("active", 999),
            ("active", 999),
            ("active", 999),
        ]
        self.write_request()

        result = self.process()

        self.assertEqual(result["state"], "rolled_back")
        self.assertEqual(result["reason"], "protected_service_changed")
        self.assertEqual(self.app.resolve(), self.old_release.resolve())
        self.assertEqual(len(self.restart_calls()), 4)
        self.assertNotIn("steve-gateway.service", [call[-1] for call in self.restart_calls()])

    def test_repeated_published_commit_only_confirms_health(self):
        self.write_request()
        first = self.process()
        self.assertEqual(first["state"], "published")

        self.runner.calls.clear()
        self.runner.http_calls.clear()
        self.write_request()
        repeated = self.process()

        self.assertEqual(repeated["state"], "published")
        self.assertEqual(repeated["commit"], COMMIT_NEW)
        self.assertEqual(self.restart_calls(), [])
        self.assertEqual(self.compose_up_calls(), [])
        self.assertTrue(self.runner.http_calls)

    def test_config_load_rejects_group_readable_file(self):
        config_path = self.root / "deployer.json"
        config_path.write_text(
            json.dumps(
                {
                    "platform_root": str(self.platform_root),
                    "git_mirror": str(self.mirror),
                    "branch": "main",
                    "image_repository": IMAGE_REPOSITORY,
                    "compose_file": str(self.compose),
                    "compose_service": "panel",
                    "services": ["doers-control.service"],
                    "protected_services": ["steve-gateway.service"],
                    "health_url": "https://health.invalid/api/health",
                    "health_host_header": None,
                    "office_db": str(self.office_db),
                    "keep_releases": 2,
                }
            ),
            encoding="utf-8",
        )
        config_path.chmod(0o644)
        with (
            patch.object(deployer_module, "ROOT_UID", os.getuid()),
            patch.object(deployer_module, "ROOT_GID", os.getgid()),
            self.assertRaises(Rejected),
        ):
            Config.load(config_path)

    def test_rejects_symlink_request(self):
        real = self.root / "external-release.json"
        self.write_request(path=real)
        (self.requests / f"{COMMIT_NEW}.json").symlink_to(real)
        self.assert_rejected("invalid_request")

    def test_rejects_oversize_request(self):
        request = self.write_request()
        with request.open("r+b") as stream:
            stream.truncate(deployer_module.MAX_REQUEST + 1)
        self.assert_rejected("invalid_request")

    def test_does_not_claim_hidden_staging_request(self):
        staged = self.write_request(path=self.requests / f".{COMMIT_NEW}.json")
        self.assertIsNone(self.process())
        self.assertTrue(staged.is_file())
        self.assertEqual(self.runner.calls, [])

    def test_rejects_initial_app_directory_instead_of_symlink(self):
        self.app.unlink()
        self.app.mkdir()
        self.write_request()
        self.assert_rejected("app_not_symlink", app_unchanged=False)

    def test_retention_keeps_current_and_previous_by_mtime(self):
        stale_old = self.releases / ("4" * 40)
        stale_newer = self.releases / ("5" * 40)
        stale_old.mkdir()
        stale_newer.mkdir()
        os.utime(stale_old, (100, 100))
        os.utime(stale_newer, (200, 200))
        os.utime(self.old_release, (300, 300))
        unmanaged = self.releases / "operator-notes"
        unmanaged.mkdir()
        self.write_request()

        result = self.process()

        self.assertEqual(result["state"], "published")
        self.assertEqual(
            {
                path.name
                for path in self.releases.iterdir()
                if path.is_dir() and len(path.name) == 40
            },
            {COMMIT_OLD, COMMIT_NEW},
        )
        self.assertTrue(unmanaged.is_dir())


class ServerConfigTest(unittest.TestCase):
    def test_doers_vps_config_is_valid(self):
        path = Path(deployer_module.__file__).parent / 'configs' / 'doers-vps.json'
        data = json.loads(path.read_text())
        with patch.object(deployer_module, 'bounded_json', return_value=data):
            config = Config.load(path)
        self.assertEqual(config.branch, 'main')
        self.assertIn('steve-gateway.service', config.protected_services)
        # Reiniciado a cada publicação a partir da janela do marco 8a.
        self.assertIn('doers-provider-joao.service', config.services)
        self.assertFalse(set(config.services) & set(config.protected_services))

    def test_config_after_the_steve_container_migration_is_valid(self):
        path = Path(deployer_module.__file__).parent / 'configs' / 'doers-vps-steve-container.json'
        data = json.loads(path.read_text())
        with patch.object(deployer_module, 'bounded_json', return_value=data):
            config = Config.load(path)
        self.assertEqual(config.office_db, Path('/srv/doers/tenants/doers/state/office.sqlite'))
        # The host services of Steve are off; publishing the panel restarts only the Fazenda provider.
        self.assertEqual(config.services, ('doers-provider-joao.service',))
        self.assertIn('doers-doers.service', config.protected_services)
        self.assertNotIn('steve-gateway.service', config.services + config.protected_services)


if __name__ == "__main__":
    unittest.main()
