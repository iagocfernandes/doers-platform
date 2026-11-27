#!/usr/bin/env python3
"""Protect the Gustavo runtime's authorized private Hermes WhatsApp route."""
import argparse
from pathlib import Path
import re
import subprocess

ROOT = Path('/srv/doers/tenants/gustavo')
PYTHON = '/opt/tenant-venv/bin/python3'
FLAGS = ('DOERS_WHATSAPP_ACCESS_MANAGED', 'DOERS_WHATSAPP_NATIVE_PRIVATE')

# The operator supplies this probe rather than trusting the candidate's own tests.
PROBE = '''
from pathlib import Path
from threading import RLock
from unittest.mock import Mock

from backend.whatsapp_access_broker import AccessController, GUSTAVO_ORG

controller = AccessController.__new__(AccessController)
controller.store = Mock(scope=(GUSTAVO_ORG, "fixture", "default"), lock=RLock())
controller.runtime_ready = Mock(return_value=True)
controller.private_agent_access = Mock(return_value=True)
controller.store.db.execute.return_value.fetchone.return_value = ("fixture-person",)
controller.store.decide.return_value = {"role": "admin", "epoch": 1}
controller.shared_tool_request = Mock(return_value={"tools": ["clickup_list_workspaces"]})
chat = "123456789@s.whatsapp.net"
identity = {"chat_id": chat, "sender_id": chat}
for message in ("Cria uma tarefa pra amanhã", "Cria uma tarefa nessa lista", ""):
    result = controller.native_private_request("whatsapp_native_ingress", dict(identity, text=message))
    assert result.get("allowed") is True, "ordinary private request is not routed natively"
inventory = controller.native_private_request(
    "whatsapp_native_read_tools", dict(identity, preferred_toolkit="clickup")
)
assert {"clickup_prepare_task", "clickup_prepare_task_update"} <= set(inventory["tools"]), "ClickUp writes are missing"

root = Path("/opt/hermes")
bridge = (root / "scripts/whatsapp-bridge/bridge.js").read_text()
private_route = bridge.split("let doersPrivateRoute = null;", 1)[1].split("if (!doersPrivateRoute)", 1)[0]
assert "whatsapp_native_ingress" in private_route and "voiceNote" not in private_route, "audio is excluded"
assert "event.doersNativePrivate = true" in bridge, "authorized route marker is missing"
runner = (root / "gateway/run_turn_runner.py").read_text()
assert "*native_tools, *toolsets(ctx.source, ctx.message)" in runner, "native Hermes tools are replaced or absent"
print("native_whatsapp_contract_verified")
'''


def env_value(path, key):
    prefix = key + '='
    values = [line[len(prefix):] for line in path.read_text().splitlines() if line.startswith(prefix)]
    if len(values) != 1:
        raise ValueError(f'expected one {key} entry')
    return values[0]


def verify(image, root=ROOT):
    for name in FLAGS:
        if env_value(root / 'config/runtime.env', name) != '1':
            raise ValueError(f'{name} must be enabled')
    if not re.fullmatch(r'(?:doers-gustavo-runtime:[\w.-]+|sha256:[a-f0-9]{64})', image):
        raise ValueError('unexpected Gustavo runtime image reference')
    image_id = subprocess.check_output(
        ['docker', 'image', 'inspect', '--format', '{{.Id}}', image],
        text=True, timeout=12,
    ).strip()
    if not re.fullmatch(r'sha256:[a-f0-9]{64}', image_id):
        raise ValueError('unexpected image ID')
    subprocess.run([
        'docker', 'run', '--rm', '--network', 'none', '--read-only',
        '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
        '--memory', '256m', '--cpus', '0.5', '--pids-limit', '64',
        '--user', '22001:987', '--workdir', '/opt/platform',
        '--tmpfs', '/tmp:size=32m,mode=1777', '--env', 'DOERS_WHATSAPP_NATIVE_PRIVATE=1',
        '--entrypoint', PYTHON, image_id, '-B', '-S', '-c', PROBE,
    ], check=True, timeout=40)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', help='Candidate image; default is the configured Gustavo runtime')
    args = parser.parse_args()
    try:
        verify(args.image or env_value(ROOT / 'config/compose.env', 'TENANT_IMAGE'))
    except subprocess.CalledProcessError:
        parser.exit(1, 'Gustavo native WhatsApp image did not pass preflight.\n')
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        parser.exit(1, f'Gustavo native WhatsApp preflight failed: {exc}\n')


if __name__ == '__main__':
    main()
