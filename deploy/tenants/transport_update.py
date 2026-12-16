#!/usr/bin/env python3
"""Tenant transport maintenance. Read-only unless --apply --transport-restart.

A transient systemd service runs the worker; ExecStopPost repeats cleanup even
if the worker is killed with SIGKILL. No logout, session rename or env change.
"""
import argparse
import base64
from datetime import datetime, timedelta, timezone
import errno
import importlib.util
import inspect
import json
import os
from pathlib import Path
import re
import secrets
import signal
import sqlite3
import stat
import subprocess
import sys
import time

if __package__:
    from .tenant_profile import DEFAULT_TENANT, add_tenant_argument, load_profile
else:
    from tenant_profile import DEFAULT_TENANT, add_tenant_argument, load_profile

SESSION='/tenant/home/whatsapp/session'
NODE='/opt/tools/node/bin/node'
BRIDGE='/opt/hermes/scripts/whatsapp-bridge/bridge.js'
TERMINAL={'completed','failed','cancelled','interrupted','superseded'}

class MaintenanceError(RuntimeError):pass

def use_profile(profile):
    global PROFILE,ROOT,SOCKET_ROOT,CONTAINER,SUBNET
    PROFILE=profile
    ROOT=profile.root
    SOCKET_ROOT=profile.run_dir
    CONTAINER=profile.container
    SUBNET=str(profile.subnet)

def run(argv,timeout=120):
    result=subprocess.run(argv,capture_output=True,text=True,timeout=timeout)
    if result.returncode:raise MaintenanceError('operation_failed:'+argv[0])
    return result.stdout

def updater(source):
    spec=importlib.util.spec_from_file_location('approved_update',source/'deploy/tenants/update-runtime.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    if hasattr(module,'use_profile'):
        module.use_profile(PROFILE)
    elif PROFILE.slug!=DEFAULT_TENANT:
        raise MaintenanceError('updater_requires_tenant_support')
    return module

def read_journal(path):
    path=Path(path)
    if path.is_symlink() or path.parent.parent!=ROOT/'private-updates' or path.name!='journal.json':
        raise MaintenanceError('invalid_journal_path')
    data=json.loads(path.read_text())
    if data.get('authorized_transport_restart') is not True or not data['label'].startswith(PROFILE.maintenance_prefix):
        raise MaintenanceError('unauthorized_journal')
    return data

def save(path,data):
    temporary=path.with_name('journal.tmp')
    descriptor=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(descriptor,'w') as stream:
        json.dump(data,stream,sort_keys=True);stream.write('\n');stream.flush();os.fsync(stream.fileno())
    temporary.replace(path)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)

def rule(label,direction,action):
    return ['iptables','-w','3',action,'DOCKER-USER']+(['1'] if action=='-I' else [])+[direction,SUBNET,'-m','comment','--comment',label,'-j','DROP']

def rules(label):
    return [rule(label,direction,'-I') for direction in ('-s','-d')]

def remove_network(label):
    failed=False
    for direction in ('-s','-d'):
        try:
            removed=subprocess.run(rule(label,direction,'-D'),capture_output=True,timeout=10)
            absent=subprocess.run(rule(label,direction,'-C'),capture_output=True,timeout=10)
            if removed.returncode not in (0,1) or absent.returncode!=1:failed=True
        except (OSError,subprocess.SubprocessError):failed=True
    if failed:raise MaintenanceError('network_cleanup_failed')


def restore_acl(data):
    raw=data.get('original_acl')
    if raw is None:
        try:os.removexattr(SOCKET_ROOT,'system.posix_acl_access')
        except OSError as exc:
            if exc.errno!=errno.ENODATA:raise
    else:os.setxattr(SOCKET_ROOT,'system.posix_acl_access',base64.b64decode(raw,validate=True))
    SOCKET_ROOT.chmod(data['original_mode'])

PROBE="""import http.client,json,os
from pathlib import Path
processes=[]
for p in Path('/proc').iterdir():
 if p.name.isdigit() and int(p.name)!=os.getpid():
  try:
   args=(p/'cmdline').read_bytes().split(b'\\0')
   if args[:2]!=[b'/opt/tools/node/bin/node',b'/opt/hermes/scripts/whatsapp-bridge/bridge.js']:continue
   uid=int(next(x for x in (p/'status').read_text().splitlines() if x.startswith('Uid:')).split()[1])
   ticks=int((p/'stat').read_text().rsplit(')',1)[1].split()[19])
   processes.append({'pid':int(p.name),'uid':uid,'ticks':ticks,'own_command':True})
  except (OSError,ValueError,StopIteration):raise RuntimeError('process_identity_unknown')
c=http.client.HTTPConnection('127.0.0.1',3000,timeout=2)
result={'present':False,'processes':processes}
try:
 c.request('GET','/health');r=c.getresponse();d=json.loads(r.read(16384))
 result.update(present=True,status=d.get('status'),own_session=d.get('session')=='/tenant/home/whatsapp/session',queue=d.get('queueLength'))
 if 'authenticated' in d:result['authenticated']=d['authenticated']
except OSError:pass
finally:c.close()
print(json.dumps(result))
"""

def bridge_state(probe=PROBE):
    return json.loads(run(['docker','exec',CONTAINER,'/opt/tenant-venv/bin/python3','-S','-c',probe],timeout=8))

def validate_process(observed,expected):
    if (observed!=expected or observed.get('uid')!=PROFILE.uid or observed.get('own_command') is not True or
        type(observed.get('pid')) is not int or observed['pid']<=1 or type(observed.get('ticks')) is not int):
        raise MaintenanceError('bridge_pid_fingerprint_changed')

def connected_empty(state):
    if 'authenticated' in state and state['authenticated'] is not True:raise MaintenanceError('bridge_authentication_not_confirmed')
    if (state.get('present') is not True or state.get('status')!='connected' or
        state.get('own_session') is not True or type(state.get('queue')) is not int or state['queue']!=0 or
        len(state.get('processes',[]))!=1):raise MaintenanceError('bridge_not_connected_empty_own_session')
    validate_process(state['processes'][0],state['processes'][0])

def credentials_metadata():
    path=ROOT/'home/whatsapp/session/creds.json'
    if any(p.is_symlink() for p in (ROOT/'home',path.parent.parent,path.parent,path)):
        raise MaintenanceError('session_symlink_rejected')
    info=path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=PROFILE.uid or stat.S_IMODE(info.st_mode)!=0o600 or info.st_size<=0:
        raise MaintenanceError('private_credentials_metadata_invalid')
    return [info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns]

# The same projection runs on the host and inside the container. Only policy
# metadata and counts leave the container.
def project_policy(config, allow_all):
    c = config.get('platforms', {}).get('whatsapp', {})
    e = c.get('extra', {})
    result = {key: c.get(key, e.get(key)) for key in ('enabled', 'dm_policy', 'group_policy', 'mode')}
    result['allow_all_users'] = str(allow_all).strip().lower() in ('1', 'true', 'yes', 'on')
    for key in ('allow_from', 'allowed_users', 'group_allow_from', 'group_allowed_users'):
        value = c.get(key, e.get(key, []))
        if isinstance(value, str):
            value = [part for part in value.split(',') if part.strip()]
        result[key + '_count'] = len(value) if isinstance(value, list) else None
    return result


def policy_snapshot(*,allow_open_whatsapp=False,config_root=None):
    if config_root is not None:
        if __package__:
            from .verify_native_whatsapp import parse_yaml, read_policy_env
        else:
            from verify_native_whatsapp import parse_yaml, read_policy_env
        root = Path(config_root)
        env = read_policy_env((root / 'config/runtime.env').read_text())
        data = project_policy(parse_yaml((root / 'home/config.yaml').read_text()),
                              env.get('WHATSAPP_ALLOW_ALL_USERS', 'false'))
    else:
        code="""from pathlib import Path
import json,hermes_yaml
from gateway.platforms._shared import get_scoped_secret
config=hermes_yaml.safe_load(Path('/tenant/home/config.yaml').read_text())
allow_all=get_scoped_secret('WHATSAPP_ALLOW_ALL_USERS','false',external_fallback=True)
""" + inspect.getsource(project_policy) + "print(json.dumps(project_policy(config,allow_all)))\n"
        data=json.loads(run(['docker','exec',CONTAINER,'/opt/tenant-venv/bin/python3','-S','-c',code]))
    dm_policies=('pairing','allowlist','disabled')+(('open',) if allow_open_whatsapp else ())
    group_policies=('disabled',)+(('open','allowlist') if allow_open_whatsapp else ())
    if data.get('allow_all_users') and not allow_open_whatsapp:raise MaintenanceError('policy_requires_operator_review')
    if data['dm_policy'] not in dm_policies or data['group_policy'] not in group_policies or data['mode'] not in (None,'self-chat','bot'):
        raise MaintenanceError('policy_requires_operator_review')
    if any(value is None for key,value in data.items() if key.endswith('_count')):raise MaintenanceError('policy_counts_unknown')
    return data

def whatsapp_access_idle():
    # Public WhatsApp inference is outside native gateway/Office run counters.
    # Query only state/counts. mode=ro also sees committed WAL entries; do not
    # use immutable=1, which could hide a producer's newly queued work.
    path=ROOT/'state/whatsapp-access.sqlite'
    if path.is_symlink():raise MaintenanceError('whatsapp_access_state_unknown')
    if not path.exists():return  # First activation has no broker database yet.
    if not path.is_file():raise MaintenanceError('whatsapp_access_state_unknown')
    try:
        with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=3) as db:
            counts=dict(db.execute('SELECT state,count(*) FROM wa_inbox GROUP BY state'))
    except sqlite3.Error:
        raise MaintenanceError('whatsapp_access_state_unknown') from None
    terminal={'delivered','failed','revoked','interrupted','access_updated','access_updated_delivery_unconfirmed'}
    if any(state not in terminal|{'queued','running'} for state in counts):
        raise MaintenanceError('whatsapp_access_state_unknown')
    if counts.get('queued',0) or counts.get('running',0):
        raise MaintenanceError('whatsapp_access_work_pending')


def scheduled_cron_jobs():
    path = ROOT / 'home/cron/jobs.json'
    if any(item.is_symlink() for item in (ROOT / 'home', path.parent, path)):
        raise MaintenanceError('cron_state_unknown')
    if not path.exists():
        return []
    data = json.loads(path.read_text())
    jobs = data.get('jobs', []) if isinstance(data, dict) else data
    if not isinstance(jobs, list) or any(
            not isinstance(job, dict) or type(job.get('enabled', True)) is not bool for job in jobs):
        raise MaintenanceError('cron_state_unknown')
    return [job for job in jobs if job.get('enabled', True)]


def cron_schedule():
    def label(value):
        if not isinstance(value, str):
            return None
        return re.sub(r'[0-9]{8,}', '<oculto>', ''.join(c for c in value if c.isprintable()))[:160]

    jobs = []
    for job in scheduled_cron_jobs():
        schedule = job.get('schedule')
        timezone = job.get('timezone')
        if isinstance(schedule, dict):
            timezone = timezone or schedule.get('timezone') or schedule.get('tz')
            schedule = schedule.get('display') or schedule.get('expr') or schedule.get('kind')
        jobs.append(dict(name=label(job.get('name')) or 'Rotina sem nome',
                         schedule=label(schedule), next_run_at=label(job.get('next_run_at')),
                         timezone=label(timezone)))
    return jobs


def require_live_gateway_idle(pid):
    """Ask the live gateway itself whether any agent or delegated work is running."""
    if type(pid) is not int or pid <= 1:
        raise MaintenanceError('live_gateway_pid_unknown')
    query = """import sys
from pathlib import Path
from backend.office_view import query_active_work

pid = int(sys.argv[1])
result = query_active_work(Path('/tenant/home'), None, pid, 6)
if (not isinstance(result, dict) or result.get('pid') != pid or 'profile' in result
        or type(result.get('active_agents')) is not int or not isinstance(result.get('active_work'), list)):
    print('unknown')
elif result['active_agents'] != 0 or result['active_work']:
    print('busy')
else:
    print('idle')
"""
    result = run(['docker','exec',CONTAINER,'/opt/tenant-venv/bin/python3','-S','-c',query,str(pid)],timeout=10).strip()
    if result != 'idle':
        raise MaintenanceError('live_gateway_busy' if result == 'busy' else 'live_gateway_work_unknown')


def idle_work(u, *, allow_scheduled_cron_window=False):
    whatsapp_access_idle()
    state=json.loads((ROOT/'home/gateway_state.json').read_text())
    snapshot=dict(state,platforms={k:v for k,v in state.get('platforms',{}).items() if k!='whatsapp'})
    if allow_scheduled_cron_window:
        # A platform heartbeat can refresh updated_at without refreshing the aggregate.
        # The unscoped native query covers all work, including background delegations.
        require_live_gateway_idle(state.get('pid'))
        if state.get('active_work') is None and type(state.get('active_agents')) is int and state['active_agents'] > 0:
            snapshot['active_agents'] = 0
    u.gateway_idle(snapshot)
    for table,column in (('office_runs','status'),('office_work_executions','state')):
        if any(n for status,n in u.sqlite_counts(ROOT/'state/office.sqlite',table,column).items() if status not in TERMINAL):
            raise MaintenanceError('office_work_pending')
    for path in (ROOT/'state/provider').glob('*.sqlite'):
        if path.name=='computer-control.sqlite':
            # Desktop grants, not provider attempts: only a live viewer blocks maintenance.
            with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=3) as db:
                if db.execute('SELECT 1 FROM grants WHERE viewer IS NOT NULL LIMIT 1').fetchone():
                    raise MaintenanceError('office_desktop_in_use')
            continue
        if any(n for status,n in u.sqlite_counts(path,'provider_attempts','status').items() if status not in {'succeeded','failed','cancelled','expired'}):
            raise MaintenanceError('provider_authorization_pending')
    for name,table in (('integration.sqlite','commands'),('integration.composio.sqlite','composio_commands')):
        path=ROOT/'state'/name
        if path.exists() and u.sqlite_counts(path,table,'state').get('pending',0):raise MaintenanceError('integration_operation_pending')
    if not allow_scheduled_cron_window:
        if scheduled_cron_jobs():
            raise MaintenanceError('cron_requires_separate_drain')
        return state
    # Janela com rotinas agendadas: cada rotina ativa precisa estar comprovadamente parada e
    # com a próxima execução a mais de 10 minutos; qualquer dúvida exige drenagem separada.
    path = ROOT / 'home/cron/jobs.json'
    try:
        jobs = scheduled_cron_jobs()  # checks symlinks before reading
        raw = json.loads(path.read_text()) if path.exists() else {'jobs': []}
        if isinstance(raw, dict) and 'jobs' not in raw:
            raise MaintenanceError('cron_state_unknown')
    except (MaintenanceError, ValueError, OSError):
        raise MaintenanceError('cron_requires_separate_drain') from None
    now = datetime.now(timezone.utc)
    for job in jobs:
        if job.get('state') == 'running' or job.get('last_status') == 'running':
            raise MaintenanceError('cron_work_pending')
        if job.get('enabled') is not True or job.get('state', 'scheduled') != 'scheduled':
            raise MaintenanceError('cron_requires_separate_drain')
        try:
            when = datetime.fromisoformat(job['next_run_at'].replace('Z', '+00:00'))
            safe = when.utcoffset() is not None and when - now > timedelta(minutes=10)
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            safe = False
        if not safe:
            raise MaintenanceError('cron_requires_separate_drain')
    return state

def close_transport(expected):
    state=bridge_state();connected_empty(state);validate_process(state['processes'][0],expected)
    code="""import json,os,signal,sys
from pathlib import Path
e=json.loads(sys.argv[1]);p=Path('/proc')/str(e['pid']);args=(p/'cmdline').read_bytes().split(b'\\0')
uid=int(next(x for x in (p/'status').read_text().splitlines() if x.startswith('Uid:')).split()[1])
ticks=int((p/'stat').read_text().rsplit(')',1)[1].split()[19])
assert uid==int(sys.argv[2]) and ticks==e['ticks'] and args[:2]==[b'/opt/tools/node/bin/node',b'/opt/hermes/scripts/whatsapp-bridge/bridge.js']
os.kill(e['pid'],signal.SIGTERM)
print('transport_term_requested')
"""
    run(['docker','exec',CONTAINER,'/opt/tenant-venv/bin/python3','-S','-c',code,json.dumps(expected),str(PROFILE.uid)],timeout=8)
    deadline=time.monotonic()+8
    while time.monotonic()<deadline:
        state=bridge_state()
        if not state.get('present') and not state.get('processes'):return
        time.sleep(.2)
    raise MaintenanceError('transport_did_not_close')

REOPEN="""import json,socket
from pathlib import Path
b=json.loads(Path('/tenant/config/integration.json').read_text())
p=dict(operation='whatsapp_connect',organization_id=b['organization_id'],agent_id=b['agent_id'],profile_id='default',actor_id='00000000-0000-4000-8000-000000000001',idempotency_key=__import__('uuid').uuid4().__str__())
with socket.socket(socket.AF_UNIX) as s:
 s.settimeout(12);s.connect('/tenant/sockets/integration/broker.sock');s.sendall(json.dumps(p).encode()+b'\\n');r=b''
 while not r.endswith(b'\\n'):
  chunk=s.recv(65536);assert chunk, 'broker_eof'
  r+=chunk;assert len(r)<=1048576, 'broker_response_too_large'
 d=json.loads(r);assert 'data' in d
 print('existing_session_transport_reopen_requested')
"""

def rollback(data,u):
    # Never kill work which arrived after reopening the network.
    try:
        idle_work(u);state=bridge_state()
        if state.get('present') and not (type(state.get('queue')) is int and state['queue']==0):return False
        if state.get('processes') and not state.get('present'):return False
    except Exception:return False
    compose=ROOT/'config/compose.env';metadata=compose.stat()
    u.atomic_private(compose,u.env_replace(compose.read_text(),'TENANT_IMAGE',data['old_image']),metadata.st_uid,metadata.st_gid)
    run(['systemctl','restart',PROFILE.unit]);u.wait_healthy(data['old_image'])
    credentials_metadata()
    if not bridge_state().get('present'):
        run(['docker','exec',CONTAINER,'/opt/tenant-venv/bin/python3','-S','-c',REOPEN],timeout=20)
    return True

def cleanup(path):
    data=read_journal(path);failures=[]
    # Always attempt both network removals and ACL restoration, even if rollback fails.
    try:remove_network(data['label'])
    except Exception:failures.append('network_cleanup')
    try:
        if not data.get('success') and data.get('transport_close_requested') and not data.get('rollback_completed'):
            u=updater(Path(data['source']))
            data['rollback_completed']=rollback(data,u)
            if not data['rollback_completed']:failures.append('rollback_requires_followup_busy_or_unknown')
    except Exception:failures.append('rollback')
    finally:
        if data.get('acl_armed'):
            try:restore_acl(data)
            except Exception:failures.append('acl_cleanup')
    data['cleanup_failures']=failures;data['cleanup_attempted']=True
    save(path,data)
    if failures:raise MaintenanceError('cleanup_requires_followup:'+','.join(failures))

def worker(path):
    data=read_journal(path);u=updater(Path(data['source']));child=None
    try:
        u.verify_manifest(Path(data['source']),data['commit']);u.invariants(u.inspect())
        idle_work(u);connected_empty(bridge_state());credentials_metadata()
        if policy_snapshot()!=data['policy']:raise MaintenanceError('policy_changed_before_window')
        data['acl_armed']=True;save(path,data);u.block_panel()
        data['network_armed']=True;save(path,data)
        for rule in rules(data['label']):run(rule)
        expected=None;metadata=None
        for _ in range(3):
            idle_work(u);state=bridge_state();connected_empty(state);current=credentials_metadata()
            if expected is not None:validate_process(state['processes'][0],expected)
            if metadata is not None and current!=metadata:raise MaintenanceError('credentials_still_changing')
            expected=state['processes'][0];metadata=current;time.sleep(1)
        data['transport_close_requested']=True;save(path,data);close_transport(expected)
        u.preflight()
        log=os.open(path.parent/'updater.log',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(log,'w') as output:
            argv=[sys.executable,str(Path(data['source'])/'deploy/tenants/update-runtime.py'),
                  '--apply','--source-release',data['source'],'--commit',data['commit']]
            if hasattr(u,'use_profile'):
                argv.extend(('--tenant',PROFILE.slug))
            child=subprocess.Popen(argv,stdout=output,stderr=output)
            deadline=time.monotonic()+135
            released=False
            while child.poll() is None and time.monotonic()<deadline:
                try:info=u.inspect()
                except Exception:
                    time.sleep(.5);continue
                if not released and info['Config']['Image']==data['target_image'] and info['State']['Running']:
                    remove_network(data['label']);released=True;data['network_released']=True;save(path,data)
                time.sleep(.5)
            if child.poll() is None:raise MaintenanceError('updater_window_timeout')
            if child.returncode:raise MaintenanceError('approved_updater_failed')
            if not released:
                info=u.inspect()
                if info['Config']['Image']!=data['target_image'] or info['State']['Running'] is not True:
                    raise MaintenanceError('new_image_not_running_after_updater')
                remove_network(data['label']);released=True;data['network_released']=True;save(path,data)
        deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            state=bridge_state();gateway=json.loads((ROOT/'home/gateway_state.json').read_text())
            if (state.get('status')=='connected' and state.get('own_session') is True and
                ('authenticated' not in state or state['authenticated'] is True) and
                gateway.get('platforms',{}).get('whatsapp',{}).get('state')=='connected'):
                credentials_metadata()
                if policy_snapshot()!=data['policy']:raise MaintenanceError('policy_changed_during_update')
                data.update(success=True,connected_own_session=True,native_gateway_connected=True,no_messages_sent=True)
                save(path,data);break
            time.sleep(1)
        else:raise MaintenanceError('whatsapp_native_reconnect_timeout')
    finally:
        if child and child.poll() is None:
            child.terminate()
            try:child.wait(timeout=5)
            except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)
        cleanup(path)

def operator_script():
    path=Path(__file__).resolve()
    if path!=ROOT/'ops/transport_update.py' or Path(__file__).is_symlink():
        raise MaintenanceError('wrapper_requires_private_operator_path')
    info=path.stat();parent=path.parent.stat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or parent.st_uid!=0 or
        stat.S_IMODE(info.st_mode)&0o022 or stat.S_IMODE(parent.st_mode)&0o022):
        raise MaintenanceError('wrapper_must_be_root_owned_not_tenant_writable')
    return path


def launch(source,commit):
    script=operator_script()
    u=updater(source);u.verify_manifest(source,commit);u.invariants(u.inspect());idle_work(u)
    connected_empty(bridge_state());credentials_metadata();policy=policy_snapshot()
    nonce=secrets.token_hex(6);folder=ROOT/'private-updates'/('maintenance-'+nonce)
    folder.mkdir(mode=0o700,parents=True);folder.chmod(0o700);path=folder/'journal.json'
    try:original=os.getxattr(SOCKET_ROOT,'system.posix_acl_access')
    except OSError as exc:
        if exc.errno!=errno.ENODATA:raise
        original=None
    data={'authorized_transport_restart':True,'label':PROFILE.maintenance_prefix+nonce,'source':str(source),'commit':commit,
          'old_image':u.inspect()['Config']['Image'],'target_image':PROFILE.catalog_image(commit),
          'original_mode':stat.S_IMODE(SOCKET_ROOT.stat().st_mode),'original_acl':base64.b64encode(original).decode() if original else None,
          'policy':policy,'success':False,'acl_armed':False,'transport_close_requested':False}
    save(path,data)
    argv=['systemd-run','--unit',data['label'],'--wait','--pipe','--collect','--property=Type=exec',
          '--property=RuntimeMaxSec=180','--property=TimeoutStopSec=120','--property=KillMode=control-group',
          f'--property=ExecStopPost={sys.executable} {script} --tenant {PROFILE.slug} --cleanup {path}',
          sys.executable,str(script),'--tenant',PROFILE.slug,'--worker',str(path)]
    result=subprocess.run(argv)
    if result.returncode:raise MaintenanceError('guarded_maintenance_failed')
    final=read_journal(path)
    if not final.get('success') or final.get('cleanup_failures'):raise MaintenanceError('maintenance_not_confirmed')
    print(json.dumps({'commit':commit,'healthy':True,'whatsapp_connected':True,'native_gateway_connected':True,'messages_sent':0,'journal':str(path)},sort_keys=True))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    add_tenant_argument(p)
    p.add_argument('--apply',action='store_true');p.add_argument('--transport-restart',action='store_true')
    p.add_argument('--source-release',type=Path);p.add_argument('--commit');p.add_argument('--worker',type=Path);p.add_argument('--cleanup',type=Path)
    args=p.parse_args()
    try:
        use_profile(load_profile(args.tenant))
    except ValueError as error:
        p.error(str(error))
    if os.geteuid()!=0:raise MaintenanceError('root_operator_required')
    if args.cleanup:cleanup(args.cleanup);return
    if args.worker:
        signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(MaintenanceError('worker_terminated')))
        worker(args.worker);return
    if not args.apply:
        state=bridge_state();print(json.dumps({'connected':state.get('status')=='connected','own_session':state.get('own_session') is True,'queue_count':state.get('queue'),'policy':policy_snapshot()},sort_keys=True));return
    if not args.transport_restart or not args.source_release or not args.commit:p.error('apply requires explicit transport-restart, source-release and commit')
    source=args.source_release.resolve()
    if source.parent!=ROOT/'releases':raise MaintenanceError('invalid_source_location')
    launch(source,args.commit)

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('guarded_transport_update_failed:'+str(exc) if isinstance(exc,MaintenanceError) else 'guarded_transport_update_failed:'+type(exc).__name__,flush=True)
        raise SystemExit(1)
