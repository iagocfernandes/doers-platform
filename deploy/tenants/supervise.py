"""One unprivileged tenant cgroup; any service exit restarts the whole coherent release."""
import json
import os
from pathlib import Path
import signal
import subprocess
import time
from backend.slack_events_install import receiver_command

PYTHON = '/opt/tenant-venv/bin/python3'
BASE = [PYTHON, '-S', '-m']
CONFIG = Path('/tenant/config')
OFFICE_DATABASE = '/tenant/state/office.sqlite'
SOCKETS = Path('/tenant/sockets')
TOOLS_SOCKET = str(SOCKETS/'office/connected-tools.sock')
INTEGRATION_SOCKET = str(SOCKETS/'integration/broker.sock')
os.environ['DOERS_OFFICE_TOOLS_SOCKET'] = TOOLS_SOCKET
os.umask(0o007)
commands = [
    BASE + ['backend.tenant_runtime_service', 'broker', '--bindings', str(CONFIG/'control.json'), '--socket', str(SOCKETS/'control/broker.sock'), '--audit','/tenant/state/control.sqlite','--peer-uid','999'],
    BASE + ['backend.tenant_runtime_service', 'office_actions', '--config',str(CONFIG/'office.json'),'--database',OFFICE_DATABASE,'--socket',str(SOCKETS/'office/broker.sock'),'--peer-uid','999',
            '--connected-tools-socket', TOOLS_SOCKET, '--integration-socket', INTEGRATION_SOCKET],
    BASE + ['backend.tenant_runtime_service', 'office_provider_service', '--bindings',str(CONFIG/'provider.json'),'--socket',str(SOCKETS/'provider/provider.sock'),'--audit-directory','/tenant/state/provider','--control-socket',str(SOCKETS/'control/broker.sock'),'--peer-uid','999','--source','/opt/hermes','--python',PYTHON,'--supabase-url',os.environ['DOERS_SUPABASE_URL'],'--publishable-key',os.environ['DOERS_SUPABASE_PUBLISHABLE_KEY']],
    BASE + ['backend.tenant_runtime_service', 'tenant_integration_broker','--binding',str(CONFIG/'integration.json'),'--database','/tenant/state/integration.sqlite','--socket',INTEGRATION_SOCKET,'--home','/tenant/home','--source','/opt/hermes','--node','/opt/tools/node/bin/node','--peer-uid','999',
            '--control-socket',str(SOCKETS/'control/broker.sock'), '--office-approval-database', OFFICE_DATABASE],
    BASE + ['hermes_cli.main','gateway','run','--external-supervisor'],
]
slack_events = receiver_command(BASE, CONFIG, os.environ.get('DOERS_SLACK_EVENTS_MANAGED'))
if slack_events is not None:
    # The receiver is local-only. A separately reviewed reverse proxy is required
    # before Slack can reach it; this supervisor never publishes the port itself.
    commands.insert(-1, slack_events)
if os.environ.get('DOERS_WHATSAPP_ACCESS_MANAGED') == '1':
    commands.insert(-1, BASE + ['backend.whatsapp_access_broker', '--binding', str(CONFIG/'integration.json'),
        '--database', '/tenant/state/whatsapp-access.sqlite', '--admin-socket', str(SOCKETS/'integration/access.sock'),
        '--gateway-socket', str(SOCKETS/'access/gateway.sock'), '--office-socket', str(SOCKETS/'office/broker.sock'),
        '--integration-socket', str(SOCKETS/'integration/broker.sock')])
# A stopped container can leave Unix socket inodes in the persistent runtime mount.
for name in ('control/broker.sock','office/broker.sock','office/connected-tools.sock','provider/provider.sock','integration/broker.sock',
             'integration/access.sock','access/gateway.sock'):
    path=SOCKETS/name
    if path.is_symlink(): raise ValueError('Unexpected socket symlink')
    if path.exists():
        if not path.is_socket(): raise ValueError('Unexpected socket file')
        path.unlink()
children=[]
def stop(*_):
    for child in children:
        if child.poll() is None:
            child.terminate()
    deadline=time.time()+15
    while time.time()<deadline and any(c.poll() is None for c in children):
        time.sleep(.1)
    for child in children:
        if child.poll() is None:
            child.kill()
    raise SystemExit(0)
signal.signal(signal.SIGTERM,stop)
signal.signal(signal.SIGINT,stop)
for command in commands:
    children.append(subprocess.Popen(command))
reload_marker=Path('/tenant/home/doers-gateway-reload')
seen=reload_marker.read_text() if reload_marker.exists() else None
restarting=False
try:
    while all(child.poll() is None for child in children[:-1]):
        gateway=children[-1]
        current=reload_marker.read_text() if reload_marker.exists() else None
        if current != seen:
            seen=current
            if gateway.poll() is None:
                gateway.send_signal(signal.SIGUSR1)  # Hermes drains active turns before exiting.
                restarting=True
        if gateway.poll() is not None:
            if not restarting: break
            children[-1]=subprocess.Popen(commands[-1])
            restarting=False
        time.sleep(1)
finally:
    stop()
