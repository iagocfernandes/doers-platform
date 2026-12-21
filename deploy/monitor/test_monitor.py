from contextlib import nullcontext, redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import monitor


NOW = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
UNIT = ("systemctl", "is-active", "--quiet", "--")
DOCKER = ("docker", "inspect", "--format", "{{.State.Health.Status}}", "--type", "container", "--")


class MonitorTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.status = self.directory / "status.json"
        self.state = self.directory / "state.json"
        self.config_path = self.directory / "monitor.json"
        self.backups = self.directory / "backups"
        self.backups.mkdir()
        self.data = {
            "health_url": "http://panel.example.invalid/api/health",
            "health_host_header": "panel.example.invalid",
            "platform_services": ["doers-control.service"],
            "tenants": ["sample"],
            "backup_destination": str(self.backups),
            "deployer_status": str(self.status),
            "disk_paths": [str(self.directory)],
            "tls_host": "panel.example.invalid",
        }
        self.config = monitor.parse_config(self.data)
        self.runner = Mock(spec=monitor.Runner)
        self.runner.now.return_value = NOW
        self.runner.hostname.return_value = "sample-host"
        self.set_panel()
        self.runner.command.side_effect = self.probe_command
        self.commands = {}
        self.runner.disk_free_percent.return_value = 25
        self.runner.tls_expires_at.return_value = NOW + timedelta(days=30)
        self.runner.send.return_value = True
        self.write_deployer()
        self.backup(NOW - timedelta(hours=4))

    def set_panel(self, compatible=True):
        self.runner.get.return_value = (200, json.dumps({"control_protocol": {"compatible": compatible}}))

    def write_deployer(self, state="published", updated=NOW, commit="a" * 40):
        self.status.write_text(json.dumps({
            "format": "doers-deployer-status-v1",
            "state": state,
            "commit": commit,
            "previous_commit": "b" * 40,
            "panel_image": None,
            "reason": "untrusted-deployer-content",
            "updated_at": monitor.timestamp(updated),
        }))

    def backup(self, created, **overrides):
        stamp = created.strftime(monitor.STAMP_FORMAT)
        directory = self.backups / stamp
        directory.mkdir(exist_ok=True)
        manifest = directory / "manifest.json"
        manifest.write_text(json.dumps({
            "format": "doers-local-backup-v1",
            "created_at": stamp,
            "items": [{"name": "fixture", "kind": "sqlite", "file": "fixture.sqlite",
                       "size": 32, "sha256": "c" * 64}],
            **overrides,
        }))
        return manifest

    def probe_command(self, *args):
        if args[:-1] == UNIT:
            self.assertIn(args[-1], ("doers-control.service", "doers-sample.service"))
            default = subprocess.CompletedProcess(args, 0, "", "")
        else:
            self.assertEqual(args, (*DOCKER, "doers-sample-runtime"))
            default = subprocess.CompletedProcess(args, 0, "healthy\n", "")
        return self.commands.get(args[-1], default)

    def run_once(self, config=None, webhook=None):
        output = io.StringIO()
        with redirect_stdout(output):
            status = monitor.run_monitor(config or self.config, self.runner, self.state, webhook)
        return status, [json.loads(line) for line in output.getvalue().splitlines()]

    def write_config(self, **changes):
        self.config_path.write_text(json.dumps({**self.data, **changes}))
        self.config_path.chmod(0o600)

    def run_main(self):
        # Substitute ownership metadata while preserving the real mode check on the open fd.
        real_fstat = monitor.os.fstat

        def root_owned(fd):
            info = real_fstat(fd)
            return Mock(st_mode=info.st_mode, st_uid=0, st_gid=0)

        output = io.StringIO()
        with patch.object(monitor.os, "fstat", side_effect=root_owned), redirect_stdout(output):
            code = monitor.main(["--config", str(self.config_path)], runner=self.runner,
                                state_path=self.state)
        return code, output.getvalue()

    def test_all_checks_ok_and_no_external_send_by_default(self):
        self.assertEqual(self.run_once(), (0, []))
        state = json.loads(self.state.read_text())
        self.assertEqual(set(state["checks"]), {
            "panel_health", "unit_active:doers-control.service", "unit_active:doers-sample.service",
            "tenant_container_health:sample", "backup_fresh", "deployer", "tls_expiry",
            monitor.disk_free(self.directory, 10, self.runner).id,
        })
        self.assertTrue(all(entry["state"] == "ok" for entry in state["checks"].values()))
        self.runner.send.assert_not_called()
        self.runner.get.assert_called_once_with(self.data["health_url"], self.data["health_host_header"])
        self.runner.tls_expires_at.assert_called_once_with(self.data["tls_host"])
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)

    def test_all_checks_alert_and_outputs_only_short_codes(self):
        self.set_panel(False)
        for name in ("doers-control.service", "doers-sample.service"):
            self.commands[name] = subprocess.CompletedProcess([], 3, "", "private-unit-data")
        self.commands["doers-sample-runtime"] = subprocess.CompletedProcess([], 0, "unhealthy", "private-docker")
        self.write_deployer("failed_needs_operator")
        self.runner.disk_free_percent.return_value = 9
        self.runner.tls_expires_at.return_value = NOW + timedelta(days=13)
        self.runner.now.return_value = NOW + timedelta(hours=23)
        status, events = self.run_once()
        self.assertEqual(status, 1)
        self.assertEqual(sorted(event["code"] for event in events), sorted([
            "control_incompatible", "unit_inactive", "unit_inactive", "container_unhealthy",
            "backup_stale", "failed_needs_operator", "disk_low", "tls_expiring",
        ]))
        self.assertTrue(all(event["state"] == "alert" for event in events))
        for private_value in ("private-unit-data", "private-docker", "untrusted-deployer-content", str(self.directory)):
            self.assertNotIn(private_value, json.dumps(events))
        self.runner.send.assert_not_called()

    def test_panel_accepts_null_and_rejects_bad_responses(self):
        self.set_panel(None)
        self.assertEqual(self.run_once(), (0, []))
        for status, body, expected in (
            (302, "", "panel_http_status"),
            (503, "", "panel_http_status"),
            (200, "invalid JSON", "panel_invalid_response"),
            (200, '{"control_protocol":{}}', "panel_invalid_response"),
        ):
            with self.subTest(expected=expected, status=status):
                self.runner.get.return_value = (status, body)
                self.assertEqual(monitor.panel_health(self.config, self.runner).code, expected)
        self.runner.get.side_effect = OSError("private transport data")
        self.assertEqual(monitor.panel_health(self.config, self.runner).code, "panel_unreachable")

    def test_backup_ignores_invalid_manifests_and_future_backups(self):
        self.backup(NOW - timedelta(hours=1), format="invalid")
        self.backup(NOW - timedelta(hours=2), items=[])
        self.backup(NOW - timedelta(hours=3), created_at="invalid")
        self.backup(NOW + timedelta(hours=24))
        self.assertEqual(monitor.newest_backup(self.backups, NOW), NOW - timedelta(hours=4))
        self.assertEqual(monitor.backup_fresh(self.config, NOW).state, "ok")
        self.assertEqual(monitor.backup_fresh(self.config, NOW + timedelta(hours=22)).code,
                         "backup_stale")
        empty = self.directory / "empty"
        empty.mkdir()
        config = monitor.parse_config({**self.data, "backup_destination": str(empty)})
        self.assertEqual(monitor.backup_fresh(config, NOW).code, "backup_missing")

    def test_deployer_healthy_rejected_and_unreadable_states(self):
        for healthy in ("idle", "running", "published"):
            self.write_deployer(healthy)
            self.assertEqual(monitor.deployer_status(self.status).state, "ok")
        self.write_deployer("rejected")
        self.assertEqual(self.run_once()[1][0]["code"], "rejected")
        self.status.write_text('{"format":"doers-deployer-status-v1"}')
        self.assertEqual(monitor.deployer_status(self.status).code, "deployer_invalid_status")
        self.status.unlink()
        self.assertEqual(monitor.deployer_status(self.status).code, "deployer_unavailable")

    def test_rollback_is_reported_once_per_occurrence_even_after_reminder_window(self):
        self.write_deployer("failed_needs_operator")
        self.assertEqual(self.run_once()[0], 1)
        self.write_deployer("rolled_back")
        self.assertEqual(self.run_once()[1][0]["code"], "rolled_back")
        self.runner.now.return_value = NOW + timedelta(hours=7)
        self.assertEqual(self.run_once(), (1, []))
        self.write_deployer("rolled_back", updated=self.runner.now.return_value)
        self.assertEqual(self.run_once()[1][0]["code"], "rolled_back")
        self.assertEqual(self.run_once(), (1, []))
        self.write_deployer("published")
        status, events = self.run_once()
        self.assertEqual(status, 0)
        self.assertEqual(events[0]["state"], "ok")

    def test_probe_failures_remain_local_to_the_affected_checks(self):
        self.runner.command.side_effect = subprocess.TimeoutExpired("private-command", 10)
        self.runner.disk_free_percent.side_effect = OSError("private-path")
        self.runner.tls_expires_at.side_effect = monitor.ssl.SSLError("private-host")
        status, events = self.run_once()
        self.assertEqual(status, 1)
        self.assertCountEqual([event["code"] for event in events], [
            "unit_unavailable", "unit_unavailable", "container_unavailable",
            "disk_unavailable", "tls_unavailable",
        ])

    def test_transition_reminder_and_resolution(self):
        self.assertEqual(self.run_once(), (0, []))
        self.set_panel(False)
        self.runner.now.return_value = NOW + timedelta(minutes=5)
        status, events = self.run_once()
        self.assertEqual(status, 1)
        self.assertEqual(events, [{
            "host": "sample-host", "check": "panel_health", "state": "alert",
            "code": "control_incompatible", "since": "2026-12-09T12:05:00Z",
        }])
        self.assertEqual(self.run_once(), (1, []))

        # Changing an alert's code is not a change of state.
        self.runner.get.return_value = (503, "untrusted-error")
        self.runner.now.return_value = NOW + timedelta(hours=6, minutes=4)
        self.assertEqual(self.run_once(), (1, []))
        self.runner.now.return_value += timedelta(minutes=1)
        status, events = self.run_once()
        self.assertEqual(status, 1)
        self.assertEqual(events[0]["code"], "panel_http_status")
        self.assertEqual(events[0]["since"], "2026-12-09T12:05:00Z")
        self.assertEqual(self.run_once(), (1, []))

        self.set_panel(True)
        self.runner.now.return_value += timedelta(minutes=5)
        status, events = self.run_once()
        self.assertEqual(status, 0)
        self.assertEqual(events, [{
            "host": "sample-host", "check": "panel_health", "state": "ok",
            "code": "ok", "since": "2026-12-09T18:10:00Z",
        }])
        self.assertEqual(self.run_once(), (0, []))

    def test_webhook_failure_is_journaled_and_redacted(self):
        url = "https://adapter.example.invalid/fictitious-private-token"
        url_file = self.directory / "webhook.url"
        url_file.write_text(url + "\n")
        url_file.chmod(0o600)
        self.write_config(notify={"kind": "webhook", "url_file": str(url_file)})
        self.set_panel(False)
        self.runner.send.side_effect = [TimeoutError(url), False, OSError(url)]
        status, output = self.run_main()
        self.assertEqual(status, 1)
        self.assertNotIn(url, output)
        self.assertNotIn("fictitious-private-token", output)
        event = json.loads(output)
        self.assertEqual(event.pop("event"), "notify_failed")
        self.assertEqual(event["check"], "panel_health")
        self.assertEqual(event["state"], "alert")
        self.assertEqual(self.runner.send.call_count, 3)
        for call in self.runner.send.call_args_list:
            self.assertEqual(call.args, (url, event))
            self.assertEqual(call.kwargs, {"timeout": 10})
        self.assertEqual(self.run_main(), (1, ""))

    def test_webhook_stops_after_success(self):
        url = "https://adapter.example.invalid/fictitious-private-token"
        config = monitor.parse_config({
            **self.data, "notify": {"kind": "webhook", "url_file": str(self.directory / "webhook")},
        })
        self.set_panel(False)
        self.runner.send.side_effect = [False, True]
        self.assertEqual(self.run_once(config, url), (1, []))
        self.assertEqual(self.runner.send.call_count, 2)
        self.assertEqual(set(self.runner.send.call_args.args[1]), {"host", "check", "state", "code", "since"})

    def test_insecure_webhook_file_causes_local_failure_only(self):
        url_file = self.directory / "webhook.url"
        url_file.write_text("https://adapter.example.invalid/fictitious-private-token")
        url_file.chmod(0o640)
        self.write_config(notify={"kind": "webhook", "url_file": str(url_file)})
        self.set_panel(False)
        status, output = self.run_main()
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(output)["event"], "notify_failed")
        self.assertNotIn("fictitious-private-token", output)
        self.runner.send.assert_not_called()

    def test_cli_exit_codes_and_config_mode(self):
        self.write_config()
        self.config_path.chmod(0o640)
        status, output = self.run_main()
        self.assertEqual(status, 2)
        self.assertEqual(json.loads(output), {"event": "config_invalid"})
        self.runner.get.assert_not_called()
        self.config_path.chmod(0o600)
        self.assertEqual(self.run_main(), (0, ""))
        self.set_panel(False)
        status, output = self.run_main()
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(output)["code"], "control_incompatible")

    def test_config_rejects_wrong_owner_or_unknown_keys(self):
        self.write_config()
        with patch.object(monitor.os, "fstat", return_value=Mock(
                st_mode=self.config_path.stat().st_mode, st_uid=0, st_gid=100)):
            with self.assertRaises(monitor.InvalidConfig):
                monitor.load_config(self.config_path)
        for changes in ({"unknown": "private-value"},
                        {"notify": {"kind": "journal", "url": "private-value"}}):
            self.write_config(**changes)
            status, output = self.run_main()
            self.assertEqual(status, 2)
            self.assertEqual(json.loads(output), {"event": "config_invalid"})
            self.assertNotIn("private-value", output)
        self.runner.get.assert_not_called()

    def test_bad_state_reports_an_operational_failure(self):
        self.write_config()
        self.state.write_text('{"version":1,"checks":{"panel_health":{"state":"alert"}}}')
        status, output = self.run_main()
        self.assertEqual(status, 2)
        self.assertEqual(json.loads(output), {"event": "state_error"})
        self.runner.get.assert_not_called()

    def test_failed_atomic_replace_preserves_previous_state(self):
        self.write_config()
        self.assertEqual(self.run_main(), (0, ""))
        original = self.state.read_bytes()
        self.set_panel(False)
        with patch.object(monitor.os, "replace", side_effect=OSError("private-path")):
            status, output = self.run_main()
        self.assertEqual(status, 2)
        self.assertIn("state_error", output)
        self.assertEqual(self.state.read_bytes(), original)
        self.assertEqual(list(self.directory.glob(".state-*")), [])

    def test_steve_health_is_checked_each_run_even_with_active_unit(self):
        config = monitor.parse_config(dict(self.data, tenants=["doers"],
                                           platform_services=["doers-doers.service"]))
        active = subprocess.CompletedProcess([], 0, "", "")
        self.runner.command.side_effect = None
        self.runner.command.return_value = active
        with (patch.object(monitor, "load_config", return_value=config),
              patch.object(monitor, "drop_privileges") as drop,
              patch.object(monitor.subprocess, "run") as inspect,
              patch.object(monitor, "journal") as journal):
            for health, expected in [("healthy", 0), ("unhealthy", 1), ("healthy", 0)]:
                inspect.return_value = subprocess.CompletedProcess([], 0, health, "")
                self.assertEqual(monitor.main(["--run-as", "doers-monitor"],
                                             runner=self.runner, state_path=self.state), expected)
            self.assertEqual(drop.call_count, 3)
            self.assertEqual(inspect.call_count, 3)
            self.assertEqual(inspect.call_args.args[0], (
                "/usr/bin/docker", "--host=unix:///run/docker.sock", *DOCKER[1:], "doers-doers-runtime"))
            self.assertEqual([call.args[0]["code"] for call in journal.call_args_list],
                             ["container_unhealthy", "ok"])
            self.assertTrue(all(call.args[0]["check"] == "tenant_container_health:doers"
                                for call in journal.call_args_list))
            self.assertTrue(all(call.args == (*UNIT, "doers-doers.service")
                                for call in self.runner.command.call_args_list))
            inspect.side_effect = subprocess.TimeoutExpired("docker", 10)
            self.assertEqual(monitor.main(["--run-as", "doers-monitor"],
                                          runner=self.runner, state_path=self.state), 1)
            self.assertEqual(journal.call_args.args[0]["code"], "container_unavailable")

    def test_privilege_drop_happens_before_runner_starts(self):
        with (patch.object(monitor, "load_config", return_value=self.config),
              patch.object(monitor, "drop_privileges") as drop,
              patch.object(monitor, "tenant_container_health") as inspect,
              patch.object(monitor, "run_monitor") as run):
            actions = Mock()
            actions.attach_mock(inspect, "inspect")
            actions.attach_mock(drop, "drop")
            actions.attach_mock(run, "run")
            run.return_value = 0
            status = monitor.main(["--run-as", "doers-monitor-example"],
                                  runner=self.runner, state_path=self.state)
        self.assertEqual(status, 0)
        self.assertEqual([call[0] for call in actions.mock_calls], ["inspect", "drop", "run"])
        drop.assert_called_once_with("doers-monitor-example")


class RunnerTest(unittest.TestCase):
    def test_http_runner_sends_generic_json_post_with_timeout(self):
        runner = monitor.Runner()
        runner.http = Mock()
        runner.http.open.return_value = nullcontext(Mock(status=204))
        url = "https://adapter.example.invalid/fictitious-private-token"
        event = {"host": "sample-host", "check": "panel_health", "state": "alert",
                 "code": "panel_unreachable", "since": "2026-12-09T12:00:00Z"}
        self.assertTrue(runner.send(url, event, timeout=10))
        request, = runner.http.open.call_args.args
        self.assertEqual(runner.http.open.call_args.kwargs, {"timeout": 10})
        self.assertEqual(request.full_url, url)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        self.assertEqual(json.loads(request.data), event)


class ServerConfigTest(unittest.TestCase):
    def test_doers_vps_config_is_valid(self):
        data = json.loads((Path(monitor.__file__).parent / "configs" / "doers-vps.json").read_text())
        config = monitor.parse_config(data)
        # No docker group for the monitor: the Gustavo tenant is watched by its unit.
        self.assertEqual(config.tenants, ())
        self.assertIn("doers-gustavo.service", config.platform_services)

    def test_config_after_the_steve_container_migration_is_valid(self):
        data = json.loads((Path(monitor.__file__).parent / "configs" / "doers-vps-steve-container.json").read_text())
        config = monitor.parse_config(data)
        self.assertEqual(config.tenants, ("doers",))
        self.assertIn("doers-doers.service", config.platform_services)
        self.assertNotIn("steve-gateway.service", config.platform_services)


if __name__ == "__main__":
    unittest.main()
