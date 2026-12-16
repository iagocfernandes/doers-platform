#!/usr/bin/env python3
"""Operator-only tenant config reload with an optional verified target image; read-only unless --apply --reload-config.

A staged migration applies three private configuration files inside the stopped
window. A transient systemd guardian repeats cleanup after SIGKILL.
"""
import argparse
import base64
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import secrets
import re
import shlex
import signal
import stat
import subprocess
import sys
import time

sys.dont_write_bytecode=True
if __package__:
    from . import transport_update as b
    from . import native_whatsapp_migrate as migration
    from .tenant_profile import DEFAULT_TENANT, add_tenant_argument, load_profile
else:
    import transport_update as b
    import native_whatsapp_migrate as migration
    from tenant_profile import DEFAULT_TENANT, add_tenant_argument, load_profile

Error=b.MaintenanceError
DEFAULT_UPDATER_COMMIT='40e1f58997075c9be215fb473921c60d5e230fb1'
VERIFIER = Path(__file__).with_name('verify_native_whatsapp.py').absolute()
EXEC_PRE_FIELDS = re.compile(r'\{\s*path=([^;\n]+);\s*argv\[\]=([^\n]*?)(?:\s+;\s+|\s*\})')
PYTHON_PRECHECK_EXECUTABLE = re.compile(r'(?:python|pypy)(?:3(?:\.\d+)?t?)?')
PYTHON_PRECHECK_FLAGS = frozenset(('-B', '-E', '-I', '-P', '-s', '-S', '-u'))


class StagedPreflightError(Error):
    def __init__(self, code):
        super().__init__(f'staged_preflight_failed:{code}')

def use_profile(profile):
    global PROFILE,ROOT,SOURCE,SERVICE,CONTAINER
    PROFILE=profile
    ROOT=profile.root
    SOURCE=ROOT/'releases'/DEFAULT_UPDATER_COMMIT if profile.slug==DEFAULT_TENANT else ROOT/'release'
    SERVICE=profile.unit
    CONTAINER=profile.container
    b.use_profile(profile)
    configure_legacy_drain(False)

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
_DEFAULT_BRIDGE_PROBE=b.PROBE.replace('processes=[]',BRIDGE_IDENTITY+'processes=[]').replace(
    _old_identity,"   if not own_bridge_command([a for a in args if a],str((p/'exe').resolve())):continue").replace(
    "'own_command':True", "'own_command':True,'bridge_mode':[a for a in args if a][-1].decode()")
_bridge_probe=_DEFAULT_BRIDGE_PROBE

def configure_legacy_drain(enabled):
    # Only pre-stop inspection may recognize the fixed, previously approved bridge.
    if type(enabled) is not bool:raise Error('invalid_legacy_drain')
    global _bridge_probe
    _bridge_probe=_DEFAULT_BRIDGE_PROBE.replace('ALLOW_LEGACY_COPIED_DRAIN=False',
        'ALLOW_LEGACY_COPIED_DRAIN='+str(enabled))

def bridge_state():
    return b.bridge_state(_bridge_probe)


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
    if image!=PROFILE.catalog_image(commit) or not re.fullmatch(r'sha256:[a-f0-9]{64}',image_id):
        raise Error('target_identity_invalid')
    if b.run(['docker','image','inspect',image,'--format','{{.Id}}']).strip()!=image_id:
        raise Error('target_image_id_mismatch')
    b.run([sys.executable, str(VERIFIER), '--tenant', PROFILE.slug, '--image', image_id], timeout=55)
    files=json.loads((source/'source-manifest.json').read_text())['files']
    code="""import hashlib,json,sys
from pathlib import Path
for name,digest in json.loads(sys.argv[1]).items():
 p=Path('/opt/platform')/name
 assert not p.is_symlink() and p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==digest,'image_source_mismatch'
print('approved_source_image_verified')
"""
    b.run(['docker','run','--rm','--network','none','--read-only','--user',f'{PROFILE.uid}:{PROFILE.gid}','--memory','256m','--cpus','0.5','--pids-limit','64',
           '--tmpfs','/tmp:size=32m,mode=1777','--entrypoint','/opt/tenant-venv/bin/python3',image,'-S','-c',code,json.dumps(files)],timeout=45)

def restore_original_image(data,u):
    path=ROOT/'config/compose.env';metadata=path.stat()
    u.atomic_private(path,u.env_replace(path.read_text(),'TENANT_IMAGE',data['image']),metadata.st_uid,metadata.st_gid)

@contextmanager
def reload_lock(path):
    fd = os.open(path.parent.parent, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Error('another_config_reload_in_progress') from None
        yield
    finally:
        os.close(fd)


@contextmanager
def staged_check(code):
    try:
        yield
    except (OSError, ValueError, Error, subprocess.SubprocessError):
        raise StagedPreflightError(code) from None


def read_systemd_verifier(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise ValueError('unsafe verifier file')
        return stream.read()


def systemd_precheck_commands():
    commands = []
    with staged_check('systemd_precheck_not_native_ready'):
        effective = b.run(['systemctl', 'show', SERVICE, '--property=ExecStartPre', '--value'], timeout=5)
        for executable, arguments in EXEC_PRE_FIELDS.findall(effective):
            if VERIFIER.name not in arguments:
                continue
            argv = shlex.split(arguments)
            scripts = [index for index, arg in enumerate(argv) if Path(arg).name == VERIFIER.name]
            if not scripts:
                continue
            interpreter = executable.strip()
            script = scripts[0]
            tenant_args = argv[script + 1:]
            selects_tenant = (tenant_args in (['--tenant', PROFILE.slug], [f'--tenant={PROFILE.slug}'])
                              or (PROFILE.slug == DEFAULT_TENANT and not tenant_args))
            # Re-run a direct Python script invocation. Preserve interpreter
            # flags and require the live invocation to select this tenant.
            if (len(scripts) != 1 or script == 0 or not Path(interpreter).is_absolute()
                    or not PYTHON_PRECHECK_EXECUTABLE.fullmatch(Path(interpreter).name)
                    or argv[0] != interpreter or not Path(argv[script]).is_absolute()
                    or any(flag not in PYTHON_PRECHECK_FLAGS for flag in argv[1:script])
                    or not selects_tenant):
                raise ValueError('unsupported verifier invocation')
            commands.append(argv[:script + 1])
        if commands:
            reference = migration.read_file(VERIFIER)
            for command in commands:
                if read_systemd_verifier(command[-1]) != reference:
                    raise ValueError('verifier mismatch')
    if not commands:
        raise StagedPreflightError('systemd_precheck_missing')
    return commands


def run_staged_verifier(command, args):
    interpreter, *flags, script = command
    if '-B' not in flags:
        flags.append('-B')
    try:
        b.run([interpreter, *flags, script, *args], timeout=55)
    except subprocess.TimeoutExpired:
        raise StagedPreflightError('verifier_timeout') from None
    except (OSError, ValueError, Error, subprocess.SubprocessError):
        raise StagedPreflightError('verifier_rejected') from None


def load_preflight_stage(relative, failure_code):
    with staged_check(failure_code):
        try:
            return migration.load_stage(ROOT, PROFILE.slug, relative)
        except AttributeError:
            # A JSON manifest with a non-object root fails load_stage's .get().
            raise ValueError('invalid stage manifest') from None


def staged_preflight(relative, image_id):
    staged, manifest, files = load_preflight_stage(relative, 'stage_invalid')
    with staged_check('staged_config_is_not_native'):
        env = migration.read_policy_env(files['config/runtime.env'].decode())
        if env.get('DOERS_WHATSAPP_ACCESS_MANAGED') != '0':
            raise ValueError('native mode required')
    with staged_check('live_config_changed_since_staging'):
        if manifest.get('original') != migration.file_hashes(migration.read_config(ROOT)):
            raise ValueError('live files changed')

    commands = systemd_precheck_commands()
    with staged_check('precheck_python_missing_pyyaml'):
        for interpreter, *_ in commands:
            b.run([interpreter, '-I', '-B', '-c', 'import yaml'], timeout=5)
    args = ['--tenant', PROFILE.slug, '--image', image_id, '--config-root', str(staged)]
    for command in commands:
        run_staged_verifier(command, args)
    local = [sys.executable, str(VERIFIER)]
    if local not in commands:
        run_staged_verifier(local, args)

    with staged_check('policy_snapshot_failed'):
        policy = b.policy_snapshot(allow_open_whatsapp=True, config_root=staged)
    _, checked, _ = load_preflight_stage(relative, 'staged_config_changed_during_preflight')
    if checked != manifest:
        raise StagedPreflightError('staged_config_changed_during_preflight')
    return manifest, policy


def container_running():
    return bool(b.run(['docker', 'ps', '--filter', f'name=^/?{CONTAINER}$', '--format', '{{.ID}}'],
                      timeout=8).strip())


def assert_stopped():
    if service_state() not in ('inactive', 'failed') or container_running():
        raise Error('runtime_not_stopped')


def apply_staged(path, data):
    _, manifest, files = migration.load_stage(ROOT, PROFILE.slug, Path(data['staged']))
    original = migration.read_config(ROOT)
    if manifest != data['stage_manifest'] or manifest['original'] != migration.file_hashes(original):
        raise Error('config_changed_before_staged_swap')
    backup = path.parent / 'original'
    for directory in (backup, backup / 'config', backup / 'home'):
        migration.private_dir(directory, create=True)
    metadata = {}
    for key, raw in original.items():
        info = migration.regular_file(ROOT / key)
        metadata[key] = dict(uid=info.st_uid, gid=info.st_gid, mode=stat.S_IMODE(info.st_mode))
        migration.write_private(backup / key, raw)
    for directory in (backup / 'config', backup / 'home', backup, path.parent):
        migration.sync_dir(directory)
    # Record rollback intent before the first replacement. ExecStopPost can
    # restore the whole set even if this process dies midway through the swap.
    data['config_backup_metadata'] = metadata
    b.save(path, data)
    for key, raw in files.items():
        migration.replace_file(ROOT / key, raw, **metadata[key])


def create_runtime():
    b.run(['docker', 'compose', '--env-file', str(ROOT / 'config/compose.env'),
           '-f', str(ROOT / 'compose.yml'), 'create', '--force-recreate', 'runtime'], timeout=45)


def idle_work(u, data):
    return b.idle_work(u, allow_scheduled_cron_window=data.get('allow_scheduled_cron_window', False))


def drain(u, data, *, rollback=False):
    metadata = fingerprint = None
    for sample in range(3):
        idle_work(u, data)
        bridge = bridge_state()
        if rollback and bridge.get('present') is False and bridge.get('processes') == []:
            process = None
        else:
            b.connected_empty(bridge)
            process = bridge['processes'][0]
        current = b.credentials_metadata()
        if sample and process != fingerprint:
            raise Error('bridge_pid_fingerprint_changed')
        if sample and metadata != current:
            raise Error('credentials_still_changing')
        metadata, fingerprint = current, process
        time.sleep(1)


def recover_staged(path, data, u):
    deadline = time.monotonic() + 40
    state = service_state()
    while state in ('activating', 'deactivating') and time.monotonic() < deadline:
        if (state == 'activating' and data.get('start_requested')
                and not data.get('network_released') and not container_running()):
            # An ExecStartPre failure can leave a Restart=always unit between
            # attempts. Cancel the retry before restoring the stopped runtime.
            b.run(['systemctl', 'stop', SERVICE], timeout=45)
            state = service_state()
            break
        time.sleep(.5)
        state = service_state()
    if state == 'active' and data.get('start_requested') and data.get('acl_armed'):
        # Re-arm ingress before checking idleness. The socket ACL stays closed
        # through recovery. An unknown, busy or foreign runtime is left alone.
        try:
            if not same_new_instance(u.inspect(), data):
                return 'active_or_unknown_left_untouched'
            for command in b.rules(data['label']):
                check = command.copy()
                check[3:6] = ['-C', 'DOCKER-USER']
                result = subprocess.run(check, capture_output=True, timeout=10)
                if result.returncode == 1:
                    b.run(command)
                elif result.returncode != 0:
                    raise Error('rollback_network_barrier_unknown')
            drain(u, data, rollback=True)
        except Exception:
            return 'active_or_unknown_left_untouched'
        b.run(['systemctl', 'stop', SERVICE], timeout=45)
    elif state not in ('inactive', 'failed'):
        return 'active_or_unknown_left_untouched'

    assert_stopped()
    backup = path.parent / 'original'
    original = migration.read_config(backup)
    if migration.file_hashes(original) != data['stage_manifest']['original']:
        raise Error('staged_rollback_backup_invalid')
    for key, raw in original.items():
        migration.replace_file(ROOT / key, raw, **data['config_backup_metadata'][key])
    if data.get('compose_change_requested'):
        restore_original_image(data, u)
    create_runtime()
    if u.inspect()['Image'] != data['image_id']:
        raise Error('rollback_image_mismatch')
    b.run(['systemctl', 'start', SERVICE], timeout=120)
    return 'original_config_restored_service_started'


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
    if not data.get('staged'):
        try:b.remove_network(data['label'])
        except Exception:errors.append('network_cleanup')
    # Keep admissions closed through recovery, including a renewed network
    # barrier when the failed new runtime had already started.
    try:
        if data.get('stop_requested') and not data.get('success') and not data.get('recovery_checked'):
            u=load_updater()
            if data.get('config_backup_metadata'):
                data['service_recovery']=recover_staged(path, data, u)
            else:
                data['service_recovery']=recover_after_failure(data,u)
            data['recovery_checked']=data['service_recovery'] not in ('active_or_unknown_left_untouched',)
    except Exception:errors.append('stopped_service_recovery')
    finally:
        try:
            if data.get('staged') and data.get('network_armed'):b.remove_network(data['label'])
        except Exception:errors.append('network_cleanup')
        try:
            if data.get('acl_armed'):
                b.restore_acl(data)
                data['acl_armed'] = False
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
    with reload_lock(path):
        worker_locked(path)


def worker_locked(path):
    data=load(path);u=load_updater()
    configure_legacy_drain(data.get('drain_legacy_copied_bridge',False))
    try:
        allow_scheduled_cron_window=data.get('allow_scheduled_cron_window',False)
        if type(allow_scheduled_cron_window) is not bool:raise Error('invalid_scheduled_cron_window')
        info=u.inspect();u.invariants(info)
        if info['Id']!=data['old_container_id'] or info['Image']!=data['image_id']:raise Error('runtime_changed_before_reload')
        idle_work(u,data);b.connected_empty(bridge_state());b.credentials_metadata()
        if data.get('image_change_requested'):
            verify_target(u,data['target_image'],data['target_image_id'],data['source_release'],data['commit'])
        if b.policy_snapshot(allow_open_whatsapp=data.get('allow_open_whatsapp',False))!=data['policy']:raise Error('policy_changed_before_reload')
        if data.get('staged'):
            manifest, policy = staged_preflight(Path(data['staged']), data.get('target_image_id', data['image_id']))
            if manifest != data['stage_manifest'] or policy != data['staged_policy']:
                raise Error('staged_config_changed_before_reload')
        data['acl_armed']=True;b.save(path,data);u.block_panel()
        data['network_armed']=True;b.save(path,data)
        for rule in b.rules(data['label']):b.run(rule)
        drain(u, data)
        if data.get('staged'):
            data['stop_requested']=True;b.save(path,data)
            b.run(['systemctl','stop',SERVICE],timeout=45)
            assert_stopped()
            apply_staged(path, data)
        if data.get('image_change_requested'):
            data['compose_change_requested']=True;b.save(path,data)
            compose=ROOT/'config/compose.env';metadata=compose.stat()
            u.atomic_private(compose,u.env_replace(compose.read_text(),'TENANT_IMAGE',data['target_image']),metadata.st_uid,metadata.st_gid)
        if not data.get('stop_requested'):
            data['stop_requested']=True;b.save(path,data)
            b.run(['systemctl','stop',SERVICE],timeout=45)
        create_runtime()
        created=u.inspect()
        if created['Id']==data['old_container_id'] or created['Image']!=data.get('target_image_id',data['image_id']):
            raise Error('same_image_recreation_failed')
        if data.get('staged'):
            data['start_requested']=True;b.save(path,data)
        b.run(['systemctl','start',SERVICE],timeout=120 if data.get('staged') else 45)
        configure_legacy_drain(False)  # New instance must use its own immutable image source.
        deadline=time.monotonic()+90;released=False
        while time.monotonic()<deadline:
            if data.get('staged') and service_state() in ('inactive','failed'):
                raise Error('staged_service_did_not_start')
            try:info=u.inspect()
            except Exception:time.sleep(.5);continue
            if not released and same_new_instance(info,data):
                b.remove_network(data['label']);released=True;data['network_released']=True;b.save(path,data)
            if released and same_new_instance(info,data) and (info['State'].get('Health') or {}).get('Status')=='healthy':break
            time.sleep(.5)
        else:raise Error('same_image_reload_health_timeout')
        u.invariants(info);deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            bridge=bridge_state();gateway=json.loads((ROOT/'home/gateway_state.json').read_text())
            if (bridge.get('status')=='connected' and bridge.get('own_session') is True and
                ('authenticated' not in bridge or bridge['authenticated'] is True) and
                gateway.get('platforms',{}).get('whatsapp',{}).get('state')=='connected'):
                b.credentials_metadata()
                if not bridge_mode_matches(bridge,data.get('expected_whatsapp_mode')):
                    raise Error('unexpected_whatsapp_mode_after_reload')
                if b.policy_snapshot(allow_open_whatsapp=data.get('allow_open_whatsapp',False))!=data.get('staged_policy',data['policy']):raise Error('policy_changed_during_reload')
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
           *, staged=None, allow_scheduled_cron_window=False):
    if type(allow_scheduled_cron_window) is not bool:raise Error('invalid_scheduled_cron_window')
    if drain_legacy_copied_bridge and not target:raise Error('legacy_drain_requires_verified_target')
    configure_legacy_drain(drain_legacy_copied_bridge)
    script=operator_script();u=load_updater();info=u.inspect();u.invariants(info)
    if target:verify_target(u,target['target_image'],target['target_image_id'],target['source_release'],target['commit'])
    stage_data = {}
    if staged is not None:
        manifest, staged_policy = staged_preflight(staged, target['target_image_id'] if target else info['Image'])
        stage_data = dict(staged=str(staged), stage_manifest=manifest, staged_policy=staged_policy)
        # The new policy was explicitly selected and verified as closed DM and
        # allowlisted/disabled groups. The old policy may be overlay-open.
        allow_open_whatsapp = True
    b.idle_work(u, allow_scheduled_cron_window=allow_scheduled_cron_window)
    b.connected_empty(bridge_state());b.credentials_metadata();policy=b.policy_snapshot(allow_open_whatsapp=allow_open_whatsapp)
    nonce=secrets.token_hex(6);folder=ROOT/'private-updates'/('config-reload-'+nonce)
    if staged is None:
        folder.mkdir(parents=True,mode=0o700);folder.chmod(0o700)
    else:
        migration.private_dir(folder.parent, create=True, exact=False)
        migration.private_dir(folder, create=True)
    path=folder/'journal.json'
    import errno
    try:original=os.getxattr(b.SOCKET_ROOT,'system.posix_acl_access')
    except OSError as exc:
        if exc.errno!=errno.ENODATA:raise
        original=None
    data={'kind':'same_image_config_reload','authorized_transport_restart':True,'label':PROFILE.maintenance_prefix+'reload-'+nonce,
          'old_container_id':info['Id'],'image':info['Config']['Image'],'image_id':info['Image'],
          'original_mode':stat.S_IMODE(b.SOCKET_ROOT.stat().st_mode),'original_acl':base64.b64encode(original).decode() if original else None,
          'policy':policy,'stop_requested':False,'acl_armed':False,'success':False}
    if expected_mode is not None:data['expected_whatsapp_mode']=expected_mode
    data['allow_open_whatsapp']=allow_open_whatsapp
    data['drain_legacy_copied_bridge']=drain_legacy_copied_bridge
    data['allow_scheduled_cron_window']=allow_scheduled_cron_window
    data.update(stage_data)
    if target:data.update(target,image_change_requested=True)
    b.save(path,data)
    argv=['systemd-run','--unit',data['label'],'--wait','--pipe','--collect','--property=Type=exec',
          '--property=RuntimeMaxSec=360' if staged is not None else '--property=RuntimeMaxSec=180',
          '--property=TimeoutStopSec=300' if staged is not None else '--property=TimeoutStopSec=180',
          '--property=KillMode=control-group',
          f'--property=ExecStopPost={sys.executable} {script} --tenant {PROFILE.slug} --cleanup {path}',
          sys.executable,str(script),'--tenant',PROFILE.slug,'--worker',str(path)]
    result=subprocess.run(argv)
    final=load(path)
    if result.returncode or not final.get('success') or final.get('cleanup_failures'):
        print(json.dumps({'operator_followup_required':True,'service_recovery':final.get('service_recovery'),
                          'active_service_not_restarted_by_cleanup':final.get('service_recovery')=='active_or_unknown_left_untouched',
                          'journal':str(path)},sort_keys=True))
        raise Error('config_reload_not_confirmed_operator_followup_required')
    report = {key:final.get(key) for key in ('success','image_unchanged','container_changed',
              'whatsapp_connected','native_gateway_connected','integration_setup','messages_sent')}
    if staged is not None:
        report['journal'] = str(path)
    print(json.dumps(report,sort_keys=True))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--apply',action='store_true');p.add_argument('--reload-config',action='store_true')
    add_tenant_argument(p)
    p.add_argument('--worker',type=Path);p.add_argument('--cleanup',type=Path)
    p.add_argument('--target-image');p.add_argument('--target-image-id');p.add_argument('--source-release',type=Path);p.add_argument('--commit')
    p.add_argument('--expected-whatsapp-mode',choices=('self-chat','bot'))
    p.add_argument('--staged',type=Path,help='Tenant-relative private-updates/native-whatsapp-NONCE')
    p.add_argument('--allow-open-whatsapp',action='store_true',help='Explicit owner-authorized open DM/group intake policy')
    p.add_argument('--allow-scheduled-cron-window',action='store_true',
                   help='Authorize a window with enabled Hermes cron jobs only if every next run is more than 10 minutes away')
    p.add_argument('--drain-legacy-copied-bridge',action='store_true',help='Drain only the hash-locked previously reviewed copied bridge before upgrading; new instance must match image')
    args=p.parse_args()
    try:
        use_profile(load_profile(args.tenant))
    except ValueError as error:
        p.error(str(error))
    if os.geteuid()!=0:raise Error('root_operator_required')
    if args.cleanup:
        load(args.cleanup)
        with reload_lock(args.cleanup):
            cleanup(args.cleanup)
        return
    if args.worker:
        signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(Error('reload_worker_terminated')))
        worker(args.worker);return
    if args.apply and not args.reload_config:p.error('apply requires explicit --reload-config')
    values=(args.target_image,args.target_image_id,args.source_release,args.commit)
    if (args.apply or args.staged is not None) and any(values) and not all(values):
        p.error('target image requires locked ID, source release and commit')
    if not args.apply:
        jobs = b.cron_schedule()
        observation = {'read_only': True, 'scheduled_cron': jobs,
                       'requires_allow_scheduled_cron_window': bool(jobs) and not args.allow_scheduled_cron_window}
        if args.staged is not None:
            try:
                with staged_check('verifier_rejected'):
                    image_id = args.target_image_id or inspect_runtime().get('Image')
                    if not image_id:
                        raise ValueError('missing runtime image')
                staged_preflight(args.staged, image_id)
            except StagedPreflightError as exc:
                observation.update(systemd_precheck_ready=False, staged_preflight_error=str(exc))
            else:
                observation['systemd_precheck_ready'] = True
        try:
            state=bridge_state()
            observation.update(connected=state.get('status')=='connected', queue_count=state.get('queue'))
            observation['policy'] = b.policy_snapshot(allow_open_whatsapp=args.allow_open_whatsapp)
        except Error as exc:
            observation['policy_error'] = str(exc)
        print(json.dumps(observation,sort_keys=True))
        return 1 if ('policy_error' in observation or 'staged_preflight_error' in observation) else None
    target=dict(target_image=args.target_image,target_image_id=args.target_image_id,source_release=str(args.source_release),commit=args.commit) if all(values) else None
    options = {}
    if args.staged is not None:
        options['staged'] = args.staged
    if args.allow_scheduled_cron_window:
        options['allow_scheduled_cron_window'] = True
    launch(target,args.expected_whatsapp_mode,args.allow_open_whatsapp,args.drain_legacy_copied_bridge,**options)

if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception as exc:
        print('config_reload_failed:'+str(exc) if isinstance(exc,Error) else 'config_reload_failed:'+type(exc).__name__,flush=True)
        raise SystemExit(1)
