#!/usr/bin/env python3
"""Operator-only Gustavo config reload with an optional verified target image; read-only unless --apply --reload-config.

Does not read runtime.env or credentials, install a key, build an image, or call
updater.apply. A transient systemd guardian repeats cleanup after SIGKILL.
"""
import argparse
import base64
import importlib.util
import json
import os
from pathlib import Path
import secrets
import re
import signal
import stat
import subprocess
import sys
import time

ROOT=Path('/srv/doers/tenants/gustavo')
SOURCE=ROOT/'releases/f80a27413035e6f780e3c78d40c7dad4c6032069'
SERVICE='doers-gustavo.service'
CONTAINER='doers-gustavo-runtime'
sys.dont_write_bytecode=True
spec=importlib.util.spec_from_file_location('transport_base',ROOT/'ops/transport_update.py')
# Tests can supply the local reviewed module; production always uses root-owned OPS.
if not spec.origin or not Path(spec.origin).is_file():
    spec=importlib.util.spec_from_file_location('transport_base',Path(__file__).with_name('transport_update.py'))
b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)
Error=b.MaintenanceError

# Hermes copies its bridge sources into the tenant home before starting Node.
# Recognize only those two exact locations and verify the copied source bytes.
BRIDGE_IDENTITY="""import hashlib
NATIVE_BRIDGE=Path('/opt/hermes/scripts/whatsapp-bridge')
COPIED_BRIDGE=Path('/tenant/home/scripts/whatsapp-bridge')
# Operator-only drain of the exact reviewed b0d9bc bridge; never a runtime fallback.
ALLOW_LEGACY_COPIED_DRAIN=False
APPROVED_LEGACY_BRIDGE='4c85fd06d39a76e99ae4341591b57dcd94f54247240aaada16efceb1792f2726'
def bridge_sources(root):
 for ancestor in (root,*root.parents):
  if ancestor.is_symlink():raise RuntimeError('bridge_source_symlink')
 result={}
 for directory,children,files in os.walk(root,followlinks=False):
  children[:]=[name for name in children if name!='node_modules']
  for name in children+files:
   if (Path(directory)/name).is_symlink():raise RuntimeError('bridge_source_symlink')
  for name in files:
   path=Path(directory)/name
   result[path.relative_to(root).as_posix()]=hashlib.sha256(path.read_bytes()).hexdigest()
 if 'bridge.js' not in result or 'package.json' not in result:raise RuntimeError('bridge_sources_missing')
 return result
def own_bridge_command(args,exe):
 if len(args)!=8 or args[0]!=b'/opt/tools/node/bin/node' or exe!='/opt/tools/node/bin/node':return False
 if args[2:7]!=[b'--port',b'3000',b'--session',b'/tenant/home/whatsapp/session',b'--mode'] or args[7] not in (b'self-chat',b'bot'):return False
 script=args[1].decode()
 if script not in (str(NATIVE_BRIDGE/'bridge.js'),str(COPIED_BRIDGE/'bridge.js')):return False
 native=bridge_sources(NATIVE_BRIDGE)
 if script==str(COPIED_BRIDGE/'bridge.js'):
  copied=bridge_sources(COPIED_BRIDGE)
  if copied!=native:
   normalized=dict(copied,**{'bridge.js':native['bridge.js']})
   if not (ALLOW_LEGACY_COPIED_DRAIN and copied.get('bridge.js')==APPROVED_LEGACY_BRIDGE and normalized==native):
    raise RuntimeError('bridge_source_mismatch')
 return True
"""
_old_identity="   if args[:2]!=[b'/opt/tools/node/bin/node',b'/opt/hermes/scripts/whatsapp-bridge/bridge.js']:continue"
assert b.PROBE.count(_old_identity)==1
b.PROBE=b.PROBE.replace('processes=[]',BRIDGE_IDENTITY+'processes=[]').replace(
    _old_identity,"   if not own_bridge_command([a for a in args if a],str((p/'exe').resolve())):continue")
b.PROBE=b.PROBE.replace("'own_command':True", "'own_command':True,'bridge_mode':[a for a in args if a][-1].decode()")
_DEFAULT_BRIDGE_PROBE=b.PROBE

def configure_legacy_drain(enabled):
    # Only pre-stop inspection may recognize the fixed, previously approved bridge.
    if type(enabled) is not bool:raise Error('invalid_legacy_drain')
    b.PROBE=_DEFAULT_BRIDGE_PROBE.replace('ALLOW_LEGACY_COPIED_DRAIN=False',
        'ALLOW_LEGACY_COPIED_DRAIN='+str(enabled))


def bridge_mode_matches(state,expected):
    if expected is None:return True
    processes=state.get('processes',[])
    if len(processes)!=1:return False
    b.validate_process(processes[0],processes[0])
    return processes[0].get('bridge_mode')==expected

def inspect_runtime():
    # Purpose-built Docker metadata projection: never request Config.Env/key values.
    template='{"Id":{{json .Id}},"Image":{{json .Image}},"Config":{"User":{{json .Config.User}},"Image":{{json .Config.Image}}},"State":{{json .State}},"HostConfig":{{json .HostConfig}},"Mounts":{{json .Mounts}}}'
    return json.loads(b.run(['docker','inspect',CONTAINER,'--format',template]))

def load_updater():
    u=b.updater(SOURCE);u.inspect=inspect_runtime
    return u

def load(path):
    data=b.read_journal(path)
    if data.get('kind')!='same_image_config_reload':raise Error('wrong_reload_journal')
    return data

def same_new_instance(info,data):
    return (info['Id']!=data['old_container_id'] and info['Image']==data.get('target_image_id',data['image_id']) and
            info['Config']['Image']==data.get('target_image',data['image']) and info['State']['Running'] is True)

def verify_target(u,image,image_id,source,commit):
    source=Path(source).resolve()
    if source.parent!=ROOT/'releases' or source.name!=commit:raise Error('target_source_location_invalid')
    u.verify_manifest(source,commit)
    if image!='doers-gustavo-runtime:'+commit[:12]+'-catalog' or not re.fullmatch(r'sha256:[a-f0-9]{64}',image_id):
        raise Error('target_identity_invalid')
    if b.run(['docker','image','inspect',image,'--format','{{.Id}}']).strip()!=image_id:
        raise Error('target_image_id_mismatch')
    b.run([sys.executable, str(Path(__file__).with_name('verify_native_whatsapp.py')), '--image', image_id], timeout=55)
    files=json.loads((source/'source-manifest.json').read_text())['files']
    code="""import hashlib,json,sys
from pathlib import Path
for name,digest in json.loads(sys.argv[1]).items():
 p=Path('/opt/platform')/name
 assert not p.is_symlink() and p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==digest,'image_source_mismatch'
print('approved_source_image_verified')
"""
    b.run(['docker','run','--rm','--network','none','--read-only','--user','22001:987','--memory','256m','--cpus','0.5','--pids-limit','64',
           '--tmpfs','/tmp:size=32m,mode=1777','--entrypoint','/opt/tenant-venv/bin/python3',image,'-S','-c',code,json.dumps(files)],timeout=45)

def restore_original_image(data,u):
    path=ROOT/'config/compose.env';metadata=path.stat()
    u.atomic_private(path,u.env_replace(path.read_text(),'TENANT_IMAGE',data['image']),metadata.st_uid,metadata.st_gid)

def recover_after_failure(data,u):
    if not data.get('image_change_requested') or not data.get('compose_change_requested'):
        return recover_intentional_stop(data,u)
    state=service_state()
    if state in ('inactive','failed') and data.get('stop_requested'):
        restore_original_image(data,u)
        b.run(['systemctl','start',SERVICE],timeout=45)
        return 'old_image_stopped_service_started'
    # Never rollback/restart an active service after releasing the network barrier.
    return 'active_or_unknown_left_untouched'

def service_state():
    result=subprocess.run(['systemctl','is-active',SERVICE],capture_output=True,text=True,timeout=8)
    return result.stdout.strip()

def recover_intentional_stop(data,u):
    if not data.get('stop_requested'):return 'not_stopped_by_reload'
    deadline=time.monotonic()+40
    while True:
        state=service_state()
        if state in ('inactive','failed'):
            # Deliberately no gateway_idle: a stopped gateway has stale status by definition.
            b.run(['systemctl','start',SERVICE],timeout=45)
            return 'stopped_service_started'
        if state!='deactivating' or time.monotonic()>=deadline:
            # Never stop/restart an active, busy, starting or unknown service here.
            return 'active_or_unknown_left_untouched'
        time.sleep(.5)

def cleanup(path):
    data=load(path);errors=[]
    try:b.remove_network(data['label'])
    except Exception:errors.append('network_cleanup')
    # Keep panel admissions closed through optional healthy-idle rollback.
    try:
        if not data.get('success') and not data.get('recovery_checked'):
            u=load_updater()
            data['service_recovery']=recover_after_failure(data,u)
            data['recovery_checked']=data['service_recovery'] not in ('active_or_unknown_left_untouched',)
    except Exception:errors.append('stopped_service_recovery')
    finally:
        try:
            if data.get('acl_armed'):b.restore_acl(data)
        except Exception:errors.append('acl_cleanup')
    data['cleanup_failures']=errors;data['cleanup_attempted']=True;b.save(path,data)
    if errors:raise Error('reload_cleanup_requires_followup:'+','.join(errors))

SETUP_PROBE="""import json,socket
from pathlib import Path
v=json.loads(Path('/tenant/config/integration.json').read_text())
p=dict(operation='integration_catalog',organization_id=v['organization_id'],agent_id=v['agent_id'],profile_id='default',actor_id='00000000-0000-4000-8000-000000000001',query='')
with socket.socket(socket.AF_UNIX) as s:
 s.settimeout(12);s.connect('/tenant/sockets/integration/broker.sock');s.sendall(json.dumps(p).encode()+b'\\n');raw=b''
 while not raw.endswith(b'\\n'):
  chunk=s.recv(65536);assert chunk,'broker_eof';raw+=chunk;assert len(raw)<=1048576
 d=json.loads(raw)
 print(json.dumps({'configured':d.get('data',{}).get('connection_setup',{}).get('configured') is True,'error_code':d.get('error',{}).get('code')}))
"""

def setup_ready():
    value=json.loads(b.run(['docker','exec',CONTAINER,'/opt/tenant-venv/bin/python3','-S','-c',SETUP_PROBE],timeout=15))
    return value.get('configured') is True

def worker(path):
    data=load(path);u=load_updater()
    configure_legacy_drain(data.get('drain_legacy_copied_bridge',False))
    try:
        allow_scheduled_cron_window=data.get('allow_scheduled_cron_window',False)
        if type(allow_scheduled_cron_window) is not bool:raise Error('invalid_scheduled_cron_window')
        info=u.inspect();u.invariants(info)
        if info['Id']!=data['old_container_id'] or info['Image']!=data['image_id']:raise Error('runtime_changed_before_reload')
        b.idle_work(u,allow_scheduled_cron_window=allow_scheduled_cron_window)
        b.connected_empty(b.bridge_state());b.credentials_metadata()
        if data.get('image_change_requested'):
            verify_target(u,data['target_image'],data['target_image_id'],data['source_release'],data['commit'])
        if b.policy_snapshot(allow_open_whatsapp=data.get('allow_open_whatsapp',False))!=data['policy']:raise Error('policy_changed_before_reload')
        data['acl_armed']=True;b.save(path,data);u.block_panel()
        data['network_armed']=True;b.save(path,data)
        for rule in b.rules(data['label']):b.run(rule)
        metadata=None;fingerprint=None
        for _ in range(3):
            b.idle_work(u,allow_scheduled_cron_window=allow_scheduled_cron_window)
            bridge=b.bridge_state();b.connected_empty(bridge);current=b.credentials_metadata()
            if fingerprint is not None:b.validate_process(bridge['processes'][0],fingerprint)
            if metadata is not None and metadata!=current:raise Error('credentials_still_changing')
            metadata=current;fingerprint=bridge['processes'][0];time.sleep(1)
        if data.get('image_change_requested'):
            data['compose_change_requested']=True;b.save(path,data)
            compose=ROOT/'config/compose.env';metadata=compose.stat()
            u.atomic_private(compose,u.env_replace(compose.read_text(),'TENANT_IMAGE',data['target_image']),metadata.st_uid,metadata.st_gid)
        data['stop_requested']=True;b.save(path,data)
        b.run(['systemctl','stop',SERVICE],timeout=45)
        # Compose creates a fresh container using the staged env, without changing image/data.
        b.run(['docker','compose','--env-file',str(ROOT/'config/compose.env'),'-f',str(ROOT/'compose.yml'),
               'create','--force-recreate','runtime'],timeout=45)
        created=u.inspect()
        if created['Id']==data['old_container_id'] or created['Image']!=data.get('target_image_id',data['image_id']):
            raise Error('same_image_recreation_failed')
        b.run(['systemctl','start',SERVICE],timeout=45)
        configure_legacy_drain(False)  # New instance must use its own immutable image source.
        deadline=time.monotonic()+90;released=False
        while time.monotonic()<deadline:
            try:info=u.inspect()
            except Exception:time.sleep(.5);continue
            if not released and same_new_instance(info,data):
                b.remove_network(data['label']);released=True;data['network_released']=True;b.save(path,data)
            if released and (info['State'].get('Health') or {}).get('Status')=='healthy':break
            time.sleep(.5)
        else:raise Error('same_image_reload_health_timeout')
        u.invariants(info);deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            bridge=b.bridge_state();gateway=json.loads((ROOT/'home/gateway_state.json').read_text())
            if (bridge.get('status')=='connected' and bridge.get('own_session') is True and
                ('authenticated' not in bridge or bridge['authenticated'] is True) and
                gateway.get('platforms',{}).get('whatsapp',{}).get('state')=='connected'):
                b.credentials_metadata()
                if not bridge_mode_matches(bridge,data.get('expected_whatsapp_mode')):
                    raise Error('unexpected_whatsapp_mode_after_reload')
                if b.policy_snapshot(allow_open_whatsapp=data.get('allow_open_whatsapp',False))!=data['policy']:raise Error('policy_changed_during_reload')
                if not setup_ready():raise Error('integration_setup_not_ready')
                data.update(success=True,image_unchanged=not data.get('image_change_requested',False),container_changed=True,whatsapp_connected=True,
                            native_gateway_connected=True,integration_setup=True,messages_sent=0)
                b.save(path,data);break
            time.sleep(1)
        else:raise Error('whatsapp_reload_reconnect_timeout')
    finally:cleanup(path)

def operator_script():
    b.operator_script()
    path=Path(__file__).resolve();info=path.stat();parent=path.parent.stat()
    if path!=ROOT/'ops/config_reload.py' or Path(__file__).is_symlink() or info.st_uid!=0 or parent.st_uid!=0 or stat.S_IMODE(info.st_mode)&0o022 or stat.S_IMODE(parent.st_mode)&0o022:
        raise Error('reload_wrapper_requires_private_root_owned_ops_path')
    return path

def launch(target=None,expected_mode=None,allow_open_whatsapp=False,drain_legacy_copied_bridge=False,
           *,allow_scheduled_cron_window=False):
    if type(allow_scheduled_cron_window) is not bool:raise Error('invalid_scheduled_cron_window')
    if drain_legacy_copied_bridge and not target:raise Error('legacy_drain_requires_verified_target')
    configure_legacy_drain(drain_legacy_copied_bridge)
    script=operator_script();u=load_updater();info=u.inspect();u.invariants(info)
    b.idle_work(u,allow_scheduled_cron_window=allow_scheduled_cron_window)
    b.connected_empty(b.bridge_state());b.credentials_metadata();policy=b.policy_snapshot(allow_open_whatsapp=allow_open_whatsapp)
    if target:verify_target(u,target['target_image'],target['target_image_id'],target['source_release'],target['commit'])
    nonce=secrets.token_hex(6);folder=ROOT/'private-updates'/('config-reload-'+nonce)
    folder.mkdir(parents=True,mode=0o700);folder.chmod(0o700);path=folder/'journal.json'
    import errno
    try:original=os.getxattr(b.SOCKET_ROOT,'system.posix_acl_access')
    except OSError as exc:
        if exc.errno!=errno.ENODATA:raise
        original=None
    data={'kind':'same_image_config_reload','authorized_transport_restart':True,'label':'doers-gustavo-maint-reload-'+nonce,
          'old_container_id':info['Id'],'image':info['Config']['Image'],'image_id':info['Image'],
          'original_mode':stat.S_IMODE(b.SOCKET_ROOT.stat().st_mode),'original_acl':base64.b64encode(original).decode() if original else None,
          'policy':policy,'stop_requested':False,'acl_armed':False,'success':False}
    if expected_mode is not None:data['expected_whatsapp_mode']=expected_mode
    data['allow_open_whatsapp']=allow_open_whatsapp
    data['drain_legacy_copied_bridge']=drain_legacy_copied_bridge
    data['allow_scheduled_cron_window']=allow_scheduled_cron_window
    if target:data.update(target,image_change_requested=True)
    b.save(path,data)
    argv=['systemd-run','--unit',data['label'],'--wait','--pipe','--collect','--property=Type=exec',
          '--property=RuntimeMaxSec=180','--property=TimeoutStopSec=180','--property=KillMode=control-group',
          '--property=ExecStopPost='+sys.executable+' '+str(script)+' --cleanup '+str(path),sys.executable,str(script),'--worker',str(path)]
    result=subprocess.run(argv)
    final=load(path)
    if result.returncode or not final.get('success') or final.get('cleanup_failures'):
        print(json.dumps({'operator_followup_required':True,'service_recovery':final.get('service_recovery'),
                          'active_service_not_restarted_by_cleanup':final.get('service_recovery')=='active_or_unknown_left_untouched',
                          'journal':str(path)},sort_keys=True))
        raise Error('config_reload_not_confirmed_operator_followup_required')
    print(json.dumps({key:final.get(key) for key in ('success','image_unchanged','container_changed','whatsapp_connected','native_gateway_connected','integration_setup','messages_sent')},sort_keys=True))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--apply',action='store_true');p.add_argument('--reload-config',action='store_true')
    p.add_argument('--worker',type=Path);p.add_argument('--cleanup',type=Path)
    p.add_argument('--target-image');p.add_argument('--target-image-id');p.add_argument('--source-release',type=Path);p.add_argument('--commit')
    p.add_argument('--expected-whatsapp-mode',choices=('self-chat','bot'))
    p.add_argument('--allow-open-whatsapp',action='store_true',help='Explicit owner-authorized open DM/group intake policy')
    p.add_argument('--allow-scheduled-cron-window',action='store_true',
                   help='Allow enabled scheduled routines only if every next run is more than 10 minutes away')
    p.add_argument('--drain-legacy-copied-bridge',action='store_true',help='Drain only the hash-locked previously reviewed copied bridge before upgrading; new instance must match image')
    args=p.parse_args()
    if os.geteuid()!=0:raise Error('root_operator_required')
    if args.cleanup:cleanup(args.cleanup);return
    if args.worker:
        signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(Error('reload_worker_terminated')))
        worker(args.worker);return
    if not args.apply:
        if args.allow_scheduled_cron_window:
            b.idle_work(load_updater(),allow_scheduled_cron_window=True)
        state=b.bridge_state();print(json.dumps({'read_only':True,'connected':state.get('status')=='connected','queue_count':state.get('queue'),'policy':b.policy_snapshot(allow_open_whatsapp=args.allow_open_whatsapp)},sort_keys=True));return
    if not args.reload_config:p.error('apply requires explicit --reload-config')
    values=(args.target_image,args.target_image_id,args.source_release,args.commit)
    if any(values) and not all(values):p.error('target image requires locked ID, source release and commit')
    target=dict(target_image=args.target_image,target_image_id=args.target_image_id,source_release=str(args.source_release),commit=args.commit) if all(values) else None
    launch(target,args.expected_whatsapp_mode,args.allow_open_whatsapp,args.drain_legacy_copied_bridge,
           allow_scheduled_cron_window=args.allow_scheduled_cron_window)

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('config_reload_failed:'+str(exc) if isinstance(exc,Error) else 'config_reload_failed:'+type(exc).__name__,flush=True)
        raise SystemExit(1)
