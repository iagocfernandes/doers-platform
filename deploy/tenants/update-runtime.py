#!/usr/bin/env python3
"""Bounded tenant runtime update. Default is read-only preflight; --apply mutates.

Source manifests describe committed code only. Databases/homes are never copied,
removed or restored. Rollback changes the image and, if requested, runtime.env.
"""
import argparse
import ctypes
from datetime import datetime, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import time

SCRIPT_DIR=Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0,str(SCRIPT_DIR))

from tenant_profile import DEFAULT_TENANT,add_tenant_argument,load_profile

BASE='sha256:57e1f3d0eabed66b80f4d2287257946c2e168c2f5b2ceaf05a263945a8fa308e'
TERMINAL={'completed','failed','cancelled','interrupted','superseded'}
SOURCE_PREFIXES=('backend/','deploy/tenants/')

class UpdateError(RuntimeError): pass

def use_profile(profile):
    """Select the tenant while retaining the module-level API used by operators/tests."""
    global PROFILE,ROOT,SOCKET_ROOT,TENANT_UID,TENANT_GID
    global CONTAINER,SERVICE,BASE_IMAGE
    PROFILE=profile
    ROOT=profile.root
    SOCKET_ROOT=profile.run_dir
    TENANT_UID=profile.uid
    TENANT_GID=profile.gid
    CONTAINER=profile.container
    SERVICE=profile.unit
    BASE_IMAGE=profile.base_image

def command(argv, timeout=120):
    result=subprocess.run(argv,capture_output=True,text=True,timeout=timeout)
    if result.returncode: raise UpdateError('command_failed: '+argv[0])
    return result.stdout

def inspect():
    return json.loads(command(['docker','inspect',CONTAINER]))[0]

def invariants(info):
    host=info['HostConfig']
    if (info['Config']['User']!=f'{TENANT_UID}:{TENANT_GID}' or
        host['Memory']!=PROFILE.mem_limit_gib*1024**3 or host['PidsLimit']!=PROFILE.pids_limit or
        host['NanoCpus']!=1000000000 or
        host['ReadonlyRootfs'] is not True or host.get('Privileged') or
        host['RestartPolicy']['Name']!='no' or 'ALL' not in host.get('CapDrop',[]) or
        'no-new-privileges:true' not in host.get('SecurityOpt',[])):
        raise UpdateError('runtime_isolation_invariant_failed')
    if host.get('PortBindings') or host.get('PidMode')=='host' or host.get('NetworkMode')=='host':
        raise UpdateError('runtime_network_or_pid_invariant_failed')
    for mount in info['Mounts']:
        if mount['Type']=='bind' and not (mount['Source'].startswith(str(ROOT)+'/') or mount['Source']==str(SOCKET_ROOT)):
            raise UpdateError('unexpected_host_mount')

def gateway_idle(data, now=None, *, disconnected_whatsapp=False):
    now=time.time() if now is None else now
    try: age=now-datetime.fromisoformat(data['updated_at'].replace('Z','+00:00')).timestamp()
    except (ValueError,KeyError,TypeError): raise UpdateError('gateway_state_unknown') from None
    if not -5<=age<=60 or data.get('gateway_state')!='running' or data.get('restart_requested') is not False:
        raise UpdateError('gateway_not_ready_or_stale')
    if type(data.get('active_agents')) is not int or data['active_agents']!=0 or data.get('active_work'):
        raise UpdateError('gateway_busy')
    api=data.get('platforms',{}).get('api_server',{})
    if api.get('state')!='connected' or api.get('metrics',{}).get('active_runs')!=0:
        raise UpdateError('gateway_api_busy_or_unknown')
    for name,platform in data.get('platforms',{}).items():
        if name!='api_server' and platform.get('state') not in ('disabled','disconnected','stopped'):
            if (name=='whatsapp' and platform.get('state')=='fatal' and
                platform.get('error_code')=='adapter_unavailable' and disconnected_whatsapp is True):
                continue
            raise UpdateError('external_channel_requires_separate_drain')

def sqlite_counts(path,table,column):
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=3) as db:
        return dict(db.execute(f'SELECT {column},count(*) FROM {table} GROUP BY {column}'))

def preflight():
    info=inspect();invariants(info)
    if info['State'].get('Health',{}).get('Status')!='healthy': raise UpdateError('runtime_not_healthy')
    state=json.loads((ROOT/'home/gateway_state.json').read_text())
    runs=sqlite_counts(ROOT/'state/office.sqlite','office_runs','status')
    work=sqlite_counts(ROOT/'state/office.sqlite','office_work_executions','state')
    if any(count for status,count in (runs|{('execution:'+key):value for key,value in work.items()}).items()
           if status.removeprefix('execution:') not in TERMINAL): raise UpdateError('office_work_pending')
    for database in (ROOT/'state/provider').glob('*.sqlite'):
        if any(count for status,count in sqlite_counts(database,'provider_attempts','status').items()
               if status not in {'succeeded','failed','cancelled','expired'}): raise UpdateError('provider_authorization_pending')
    for database in (ROOT/'state/integration.sqlite',ROOT/'state/integration.composio.sqlite'):
        if database.exists():
            table='composio_commands' if '.composio.' in database.name else 'commands'
            if sqlite_counts(database,table,'state').get('pending',0): raise UpdateError('integration_command_pending')
    cron=ROOT/'home/cron/jobs.json'
    if cron.exists():
        store=json.loads(cron.read_text());jobs=store.get('jobs',[]) if isinstance(store,dict) else store
        if not isinstance(jobs,list) or any(not isinstance(job,dict) or job.get('enabled',True) is not False for job in jobs):
            raise UpdateError('enabled_cron_requires_separate_drain')
    probe="""import http.client,json,os
from pathlib import Path
count=0
for p in Path('/proc').iterdir():
 if p.name.isdigit() and int(p.name)!=os.getpid():
  try:args=(p/'cmdline').read_bytes()
  except OSError:continue
  if b'whatsapp-bridge'+b'/bridge.js' in args:count+=1
c=http.client.HTTPConnection('127.0.0.1',3000,timeout=2)
present=False
try:
 c.request('GET','/health');r=c.getresponse();r.read(16384);present=True
except OSError:pass
finally:c.close()
print(json.dumps({'present':present,'process_count':count}))
"""
    observed=json.loads(command(['docker','exec',CONTAINER,'/opt/tenant-venv/bin/python3','-S','-c',probe]))
    disconnected=(observed.get('present') is False and type(observed.get('process_count')) is int and observed['process_count']==0)
    gateway_idle(state,disconnected_whatsapp=disconnected)
    if not disconnected:raise UpdateError('whatsapp_pairing_or_session_requires_separate_drain')
    return {'image_id':info['Image'],'idle':True,'external_channels_active':False}

def source_files(root):
    result={}
    for folder in ('backend','deploy/tenants'):
        for path in sorted((root/folder).rglob('*')):
            if path.is_symlink(): raise UpdateError('source_symlink_rejected')
            if not path.is_file() or '__pycache__' in path.parts or path.suffix=='.pyc':continue
            if path.name.startswith(('.env','._')) or path.name in ('.DS_Store','auth.json','credentials.json'):
                raise UpdateError('private_or_unexpected_source_file')
            result[path.relative_to(root).as_posix()]=hashlib.sha256(path.read_bytes()).hexdigest()
    if 'deploy/tenants/Dockerfile.release' not in result:raise UpdateError('release_dockerfile_missing')
    return result

def verify_manifest(root,commit):
    manifest=json.loads((root/'source-manifest.json').read_text())
    if not re.fullmatch('[a-f0-9]{40}',commit) or manifest.get('commit')!=commit or manifest.get('files')!=source_files(root):
        raise UpdateError('source_commit_manifest_mismatch')
    return manifest

def write_manifest(root,commit,repository):
    names=command(['git','-C',str(repository),'ls-tree','-r','--name-only',commit,'--','backend','deploy/tenants']).splitlines()
    expected={name:hashlib.sha256(subprocess.check_output(['git','-C',str(repository),'show',commit+':'+name])).hexdigest() for name in names}
    if expected!=source_files(root):raise UpdateError('export_differs_from_committed_source')
    (root/'source-manifest.json').write_text(json.dumps({'commit':commit,'files':expected},sort_keys=True,indent=2)+'\n')

def key_from_file(path):
    metadata=path.lstat()
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid!=0 or stat.S_IMODE(metadata.st_mode)!=0o600:
        raise UpdateError('key_file_requires_root_owner_mode_600')
    value=path.read_text().strip()
    if not 16<=len(value)<=512 or any(ord(char)<33 or ord(char)>126 for char in value):
        raise UpdateError('invalid_key_file_format')
    return value

def env_replace(raw,name,value):
    lines=raw.splitlines()
    matches=[index for index,line in enumerate(lines) if line.startswith(name+'=')]
    if len(matches)>1:raise UpdateError('duplicate_environment_key')
    if matches:lines[matches[0]]=name+'='+value
    else:lines.append(name+'='+value)
    return '\n'.join(lines)+'\n'

def atomic_private(path,raw,uid,gid):
    temporary=path.with_name(path.name+'.runtime-update.tmp')
    descriptor=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(descriptor,'w') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
        os.chown(temporary,uid,gid);temporary.replace(path)
    finally:
        if temporary.exists():temporary.unlink()

def block_panel():
    """Named UID denial survives init's chmod750; the tenant owner retains IPC."""
    path=SOCKET_ROOT
    if path.is_symlink() or path.stat().st_uid!=TENANT_UID:raise UpdateError('invalid_socket_root')
    original_mode=stat.S_IMODE(path.stat().st_mode)
    try:original_acl=os.getxattr(path,'system.posix_acl_access')
    except OSError as exc:
        if exc.errno!=errno.ENODATA:raise
        original_acl=None
    library=ctypes.CDLL('libacl.so.1',use_errno=True)
    library.acl_from_text.argtypes=[ctypes.c_char_p];library.acl_from_text.restype=ctypes.c_void_p
    library.acl_set_file.argtypes=[ctypes.c_char_p,ctypes.c_int,ctypes.c_void_p]
    library.acl_free.argtypes=[ctypes.c_void_p]
    acl=library.acl_from_text(b'u::rwx,u:999:---,g::r-x,m::r-x,o::---')
    if not acl:raise UpdateError('cannot_prepare_maintenance_acl')
    try:
        if library.acl_set_file(os.fsencode(path),0x8000,acl):raise UpdateError('cannot_apply_maintenance_acl')
    finally:library.acl_free(acl)
    def restore():
        if original_acl is None:
            try:os.removexattr(path,'system.posix_acl_access')
            except OSError as exc:
                if exc.errno!=errno.ENODATA:raise
        else:os.setxattr(path,'system.posix_acl_access',original_acl)
        path.chmod(original_mode)
    return restore

def wait_healthy(image):
    deadline=time.monotonic()+90
    while time.monotonic()<deadline:
        info=inspect()
        if info['Config']['Image']==image and info['State'].get('Health',{}).get('Status')=='healthy':
            invariants(info);return info
        time.sleep(1)
    raise UpdateError('new_runtime_health_timeout')

def verify_base_image(expected=None):
    observed=command(['docker','image','inspect',BASE_IMAGE,'--format','{{.Id}}']).strip()
    # Gustavo's deployed v6 tag has a recorded digest. Other profiles still pin
    # the locally inspected ID for the complete build window.
    required=BASE if PROFILE.slug==DEFAULT_TENANT else expected
    if not observed or (required is not None and observed!=required):
        raise UpdateError('base_v6_image_mismatch')
    return observed


def apply(source,commit,key_file=None):
    verify_manifest(source,commit);baseline=preflight()
    base_image_id=verify_base_image()
    image=PROFILE.catalog_image(commit)
    command(['docker','build','--build-arg','TENANT_BASE_IMAGE='+BASE_IMAGE,
             '--build-arg',f'TENANT_UID={TENANT_UID}','--build-arg',f'TENANT_GID={TENANT_GID}',
             '--build-arg',f'TENANT_USER={PROFILE.linux_user}',
             '-f',str(source/'deploy/tenants/Dockerfile.release'),'-t',image,str(source)],timeout=600)
    verify_base_image(base_image_id)
    command([sys.executable, str(source/'deploy/tenants/verify_native_whatsapp.py'),
             '--tenant', PROFILE.slug, '--image', image], timeout=55)
    test="""import unittest
suite=unittest.defaultTestLoader.loadTestsFromNames(['backend.test_tenant_integration_broker','backend.test_tenant_integrations'])
assert suite.countTestCases()>=8
result=unittest.TextTestRunner(verbosity=0).run(suite)
assert result.wasSuccessful()
import runpy
runpy.run_path('/opt/platform/deploy/tenants/verify_whatsapp_adapter.py',run_name='__main__')
print('isolated_tests_passed',result.testsRun)
"""
    print(command(['docker','run','--rm','--network','none','--read-only','--user',f'{TENANT_UID}:{TENANT_GID}','--memory','1g','--cpus','0.5','--pids-limit','128','--tmpfs','/tmp:size=128m,mode=1777','--tmpfs','/opt/platform/dist:size=1m,mode=0555','--entrypoint','/opt/tenant-venv/bin/python3',image,'-S','-c',test],timeout=180).strip())
    key=key_from_file(key_file) if key_file else None
    compose=ROOT/'config/compose.env';runtime_env=ROOT/'config/runtime.env'
    old_compose=compose.read_text();compose_meta=compose.stat()
    old_env=runtime_env.read_text() if key else None;env_meta=runtime_env.stat()
    previous_image=command(['docker','inspect',CONTAINER,'--format','{{.Config.Image}}']).strip()
    backup=ROOT/'private-updates'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup.mkdir(parents=True,mode=0o700);backup.chmod(0o700)
    atomic_private(backup/'compose.env',old_compose,0,0)
    if key:atomic_private(backup/'runtime.env',old_env,0,0)
    restore=block_panel();changed=False
    try:
        # A bounded quiet period exceeds the 12s private protocol timeout, draining
        # requests already accepted before the ACL closed new panel admissions.
        for _ in range(15):preflight();time.sleep(1)
        if inspect()['Image']!=baseline['image_id']:raise UpdateError('runtime_changed_during_build')
        changed=True
        if key:atomic_private(runtime_env,env_replace(old_env,'DOERS_COMPOSIO_API_KEY',key),env_meta.st_uid,env_meta.st_gid)
        atomic_private(compose,env_replace(old_compose,'TENANT_IMAGE',image),compose_meta.st_uid,compose_meta.st_gid)
        command(['systemctl','restart',SERVICE]);info=wait_healthy(image)
        command(['docker','exec',CONTAINER,'/opt/tools/python/bin/python3','-S','/opt/platform/deploy/tenants/healthcheck.py'])
        record={'commit':commit,'previous_image':previous_image,'image':image,'image_id':info['Image'],'base_image_id':base_image_id,'healthy':True,'data_restored':False,'private_env_backup':bool(key)}
        atomic_private(backup/'manifest.json',json.dumps(record,indent=2)+'\n',0,0)
        print(json.dumps(record,sort_keys=True))
    except BaseException:
        if changed:
            atomic_private(compose,old_compose,compose_meta.st_uid,compose_meta.st_gid)
            if key:atomic_private(runtime_env,old_env,env_meta.st_uid,env_meta.st_gid)
            command(['systemctl','restart',SERVICE]);wait_healthy(previous_image)
        raise
    finally:restore()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    add_tenant_argument(parser)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--write-manifest',action='store_true')
    parser.add_argument('--source-release',type=Path)
    parser.add_argument('--git-repo',type=Path)
    parser.add_argument('--commit')
    parser.add_argument('--composio-key-file',type=Path)
    args=parser.parse_args()
    try:
        use_profile(load_profile(args.tenant))
    except ValueError as error:
        parser.error(str(error))
    if args.write_manifest:
        if args.apply or not args.source_release or not args.git_repo or not args.commit:parser.error('manifest requires source-release,git-repo,commit only')
        write_manifest(args.source_release,args.commit,args.git_repo);print('committed_source_manifest_written');return
    if os.geteuid()!=0:raise UpdateError('root_required_for_host_inspection')
    if args.apply:
        if not args.source_release or not args.commit:parser.error('apply requires source-release and commit')
        source=args.source_release.resolve()
        if source.parent!=ROOT/'releases' or source.is_symlink():raise UpdateError('release_must_be_in_private_tenant_releases')
        apply(source,args.commit,args.composio_key_file)
    else:
        if args.composio_key_file:parser.error('key-file requires apply')
        print(json.dumps(preflight(),sort_keys=True))

if __name__=='__main__':
    try:main()
    except (UpdateError,OSError,ValueError,KeyError,sqlite3.Error,subprocess.SubprocessError):
        # Do not print exception payloads, commands, env content, paths or upstream output.
        print('runtime_update_failed_closed',flush=True)
        raise SystemExit(1)
