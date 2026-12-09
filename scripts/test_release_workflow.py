"""Check the release workflow without contacting GitHub or GHCR."""

import re
import shutil
import subprocess
import unittest
from pathlib import Path
from urllib.parse import urlsplit

import yaml


WORKFLOW_PATH = Path(__file__).resolve().parents[1] / ".github/workflows/release.yml"
RELEASE_SHA = "${{ github.event.workflow_run.head_sha || github.sha }}"


class ReleaseWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = WORKFLOW_PATH.read_text(encoding="utf-8")
        cls.workflow = yaml.safe_load(cls.source)
        cls.jobs = cls.workflow["jobs"]
        cls.publish = cls.jobs["publish"]
        cls.dispatch = cls.jobs["verify-dispatch"]
        cls.steps = cls.publish["steps"]

    def step_using(self, action):
        steps = [step for step in self.steps if step.get("uses") == action]
        self.assertEqual(len(steps), 1, action)
        return steps[0]

    def test_triggers_and_publish_conditions(self):
        self.assertEqual(self.workflow["on"], {
            "workflow_run": {
                "workflows": ["Platform CI"],
                "types": ["completed"],
                "branches": ["main"],
            },
            "workflow_dispatch": None,
        })
        self.assertEqual(self.dispatch["if"], "github.event_name == 'workflow_dispatch'")
        self.assertEqual(self.publish["needs"], "verify-dispatch")
        expected_condition = """
            !cancelled() && (
              (github.event_name == 'workflow_run' &&
                github.event.workflow_run.conclusion == 'success' &&
                github.event.workflow_run.head_branch == 'main' &&
                github.event.workflow_run.event == 'push' &&
                github.event.workflow_run.head_sha != '' &&
                github.event.workflow_run.head_repository.full_name == github.repository) ||
              (github.event_name == 'workflow_dispatch' &&
                github.ref == 'refs/heads/main' &&
                needs.verify-dispatch.result == 'success')
            )
        """
        self.assertEqual(self.publish["if"].split(), expected_condition.split())

    def test_dispatch_queries_platform_ci_for_the_requested_sha(self):
        gate, = self.dispatch["steps"]
        self.assertEqual(gate["env"], {"GH_TOKEN": "${{ secrets.GITHUB_TOKEN }}"})
        self.assertIn('"repos/$GITHUB_REPOSITORY/actions/workflows/ci.yml/runs"', gate["run"])
        self.assertIn('--raw-field branch=main', gate["run"])
        self.assertIn('--raw-field "head_sha=$GITHUB_SHA"', gate["run"])
        self.assertIn('--raw-field status=success', gate["run"])
        self.assertIn('select(.event == "push" or .event == "workflow_dispatch")', gate["run"])

    def test_dispatch_fails_closed_on_wrong_ref_missing_ci_or_api_error(self):
        self.assertEqual(self.workflow["defaults"]["run"]["shell"], "bash")
        gate, = self.dispatch["steps"]
        fake_gh = """
gh() {
  printf 'queried CI\\n' >&2
  printf '%s\\n' "$FAKE_CI_RUNS"
  return "$FAKE_API_STATUS"
}
"""
        for ref, runs, api_status, expected_exit, queried in (
            ("refs/heads/feature", "42", "0", 1, False),
            ("refs/tags/main", "42", "0", 1, False),
            ("refs/heads/main", "", "0", 1, True),
            ("refs/heads/main", "42", "1", 1, True),
            ("refs/heads/main", "42", "0", 0, True),
        ):
            with self.subTest(ref=ref, runs=runs, api_status=api_status):
                result = subprocess.run(
                    [shutil.which("bash"), "-e", "-o", "pipefail", "-c", fake_gh + gate["run"]],
                    env={
                        "PATH": "",
                        "GITHUB_REF": ref,
                        "GITHUB_SHA": "a" * 40,
                        "GITHUB_REPOSITORY": "example/platform",
                        "FAKE_CI_RUNS": runs,
                        "FAKE_API_STATUS": api_status,
                    },
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=5,
                )
                self.assertEqual(result.returncode, expected_exit, result)
                self.assertEqual("queried CI" in result.stderr, queried)

    def test_job_permissions_and_external_access(self):
        self.assertEqual(set(self.jobs), {"verify-dispatch", "publish"})
        self.assertEqual(self.workflow["permissions"], {})
        self.assertEqual(self.dispatch["permissions"], {"actions": "read"})
        self.assertEqual(self.publish["permissions"], {"contents": "read", "packages": "write"})
        self.assertNotRegex(self.source, r"\bsecrets\b(?!\s*\.\s*GITHUB_TOKEN\b)")
        self.assertNotRegex(self.source, r"\b(?:ssh|scp|rsync)\b")
        for line in self.source.splitlines():
            if re.search(r"\bcurl\b", line):
                hosts = [urlsplit(url).hostname for url in re.findall(r"https?://[^\s\"']+", line)]
                self.assertTrue(hosts, line)
                for host in hosts:
                    self.assertTrue(host and (host == "github.com" or host.endswith(".github.com")), line)

    def test_checkout_and_concurrency_are_pinned_to_the_release_sha(self):
        self.assertEqual(self.publish["env"]["RELEASE_SHA"], RELEASE_SHA)
        checkout = self.step_using("actions/checkout@v7")
        self.assertEqual(checkout["with"]["ref"], "${{ env.RELEASE_SHA }}")
        self.assertIs(checkout["with"]["persist-credentials"], False)
        self.assertEqual(self.publish["concurrency"], {
            "group": f"platform-release-{RELEASE_SHA}",
            "cancel-in-progress": False,
        })

    def test_build_push_and_verify_use_the_commit_and_digest(self):
        self.step_using("actions/setup-node@v7")
        self.step_using("actions/setup-python@v7")
        run = "\n".join(step.get("run", "") for step in self.steps)
        commands = (
            "npm ci",
            "npm run build\n",
            "npm run build:office\n",
            "npm run build:task-editor\n",
            "docker build --file deploy/Dockerfile",
            'org.opencontainers.image.revision=$RELEASE_SHA',
            'org.opencontainers.image.source=$GITHUB_SERVER_URL/$GITHUB_REPOSITORY',
            '--tag "$panel_repository:$RELEASE_SHA"',
            'tagged_image="$PANEL_REPOSITORY:$RELEASE_SHA"',
            'docker push "$tagged_image"',
            'docker buildx imagetools inspect "$tagged_image"',
            '^sha256:[0-9a-f]{64}$',
            'build_release.py --repo . --commit "$RELEASE_SHA"',
            '--panel-image "$PANEL_REPOSITORY@$digest" --output release.json',
            'export_tree=$(mktemp -d)',
            'git archive "$RELEASE_SHA" backend dist deploy | tar -xf - -C "$export_tree"',
            'verify_release.py --release release.json --tree "$export_tree"',
        )
        position = 0
        for command in commands:
            position = run.find(command, position)
            self.assertGreaterEqual(position, 0, command)
            position += len(command)

    def test_ghcr_login_and_release_artifact(self):
        login = self.step_using("docker/login-action@v4")
        self.assertEqual(login["with"], {
            "registry": "ghcr.io",
            "username": "${{ github.actor }}",
            "password": "${{ secrets.GITHUB_TOKEN }}",
        })
        upload = self.step_using("actions/upload-artifact@v7")
        self.assertIs(self.steps[-1], upload)
        self.assertEqual(upload["with"], {
            "name": "release-${{ env.RELEASE_SHA }}",
            "path": "release.json",
            "retention-days": 90,
            "if-no-files-found": "error",
        })


if __name__ == "__main__":
    unittest.main()
