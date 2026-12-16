"""Root-only host provisioner for a fresh tenant. Run from its uploaded release folder."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from uuid import UUID

if __package__:
    from .empty_routines import initialize_empty_store
    from .tenant_profile import add_tenant_argument, load_profile
else:
    from empty_routines import initialize_empty_store
    from tenant_profile import add_tenant_argument, load_profile

parser=argparse.ArgumentParser()
add_tenant_argument(parser)
parser.add_argument('--organization-id', required=True)
parser.add_argument('--agent-id', required=True)
parser.add_argument('--organization-name', default=None)
parser.add_argument('--agent-name', default='Steve')
parser.add_argument('--root', type=Path, help='Legacy option. Must match the selected tenant root.')
args=parser.parse_args()
try:
    profile=load_profile(args.tenant)
except ValueError as error:
    parser.error(str(error))
ROOT=profile.root
if args.root is not None and args.root != ROOT:
    parser.error('--root must match the selected tenant root')
ORG,AGENT=str(UUID(args.organization_id)),str(UUID(args.agent_id))
assert ORG==args.organization_id and AGENT==args.agent_id, 'Canonical UUIDs required'
if ROOT.is_symlink():
    parser.error('Invalid tenant root')
SOURCE=Path('/srv/doers/steve-runtime/source')
SITE=Path('/srv/doers/steve/installs/5d51344dee19e974/environments/8c4d5f481212434991b75d61c65060f7/venv/lib/python3.14/site-packages')
TOOLS=Path('/srv/doers/steve-runtime/tools')
UID,GID=profile.uid,profile.gid
assert os.geteuid()==0
assert not (ROOT/'home/config.yaml').exists(), 'Already provisioned: inspect before changing'
os.umask(0o077)
for name in ('home','linux-home','workspace','state/provider','config','runtime','release'):
    (ROOT/name).mkdir(parents=True,exist_ok=True)

def ignore(directory,names):
    return [name for name in names if name in ('.git','.hermes','__pycache__','auth.json','creds.json','credentials.json','sessions') or name.startswith('.env') or '.sqlite' in name or name.endswith(('.pyc','.pyo'))]
if not (ROOT/'runtime/source').exists(): shutil.copytree(SOURCE,ROOT/'runtime/source',ignore=ignore)
if not (ROOT/'runtime/site-packages').exists(): shutil.copytree(SITE,ROOT/'runtime/site-packages',ignore=ignore)
# Editable installer points to source selected by the original tenant. PYTHONPATH replaces it.
for path in (ROOT/'runtime/site-packages').glob('__editable__*'):
    if path.is_file():path.unlink()
for path in (ROOT/'runtime/site-packages').glob('*.pth'):
    text=path.read_text()
    assert '/srv/doers' not in text and '/root' not in text, 'Unsafe dependency pth'
for srcname,dstname in (('python-3.14.9+20261021-linux-x64','python'),('node-26.12.1-linux-x64','node'),('ffmpeg-9.0.1-linux-x64','ffmpeg'),('ripgrep-15.2.0-linux-x64','ripgrep')):
    if not (ROOT/'runtime/tools'/dstname).exists(): shutil.copytree(TOOLS/srcname,ROOT/'runtime/tools'/dstname,ignore=ignore)
(ROOT/'runtime/os-libs/usr/lib/x86_64-linux-gnu').mkdir(parents=True,exist_ok=True)
for library in Path('/srv/doers/steve-runtime/os-libs/usr/lib/x86_64-linux-gnu').glob('*.so*'):
    dest=ROOT/'runtime/os-libs/usr/lib/x86_64-linux-gnu'/library.name
    if not dest.exists(): shutil.copyfile(library.resolve(),dest)
# Immutable snapshot dependencies are readable by the dedicated unprivileged UID.
for folder, dirs, files in os.walk(ROOT/'runtime'):
    os.chmod(folder, 0o755)
    for filename in files:
        item=Path(folder)/filename
        if not item.is_symlink(): os.chmod(item, item.stat().st_mode | (0o555 if item.stat().st_mode & 0o111 else 0o444))
# Never operate on the source owner's live bridge. Overlay applies only to this copied tree.
bridge=ROOT/'runtime/source/scripts/whatsapp-bridge/bridge.js'
code=bridge.read_text()
anchor='// Health check\n'
assert code.count(anchor)==1
code=code.replace(anchor,"""// Tenant-only owner disconnect; this listener is loopback inside the tenant network namespace.
app.post('/doers/disconnect', async (_req, res) => {
  try {
    if (sock && sock.authState?.creds?.registered) await sock.logout();
    else if (sock) sock.end();
    connectionState = 'disconnected';
    res.json({status:'disconnected',authenticated:false});
    setTimeout(() => process.exit(0), 100);
  } catch { res.status(503).json({error:'disconnect_failed'}); }
});
// Health check
""")
bridge.write_text(code)
# Copy only explicitly public Supabase settings; do not print/read other key values.
public={}
for line in Path('/srv/doers/platform/config/platform.env').read_text().splitlines():
    name,sep,value=line.partition('=')
    if sep and name in ('DOERS_SUPABASE_URL','DOERS_SUPABASE_PUBLISHABLE_KEY'):
        public[name]=value.strip().strip('\"').strip("'")
assert len(public)==2
import secrets
key=secrets.token_urlsafe(48)
env=dict(public,DOERS_WHATSAPP_ACCESS_MANAGED='1',WHATSAPP_MODE='bot',WHATSAPP_FORWARD_OWNER_MESSAGES='true',WHATSAPP_ALLOW_ALL_USERS='true',API_SERVER_KEY=key,API_SERVER_PORT='8642',API_SERVER_HOST='127.0.0.1',HERMES_PROFILE='default')
(ROOT/'config/runtime.env').write_text(''.join(f'{k}={v}\n' for k,v in env.items()))
identity=dict(organization_id=ORG,agent_id=AGENT)
def write(name,data):
    (ROOT/'config'/name).write_text(json.dumps(data,indent=2)+'\n')
write('control.json',[dict(identity,hermes_home='/tenant/home',timezone='America/Sao_Paulo',profile_management=True,office_profiles=[dict(id='default',name=args.agent_name,role='Assistente da operação',department='Operação')])])
write('provider.json',[dict(identity,hermes_home='/tenant/home',allow_provider_changes=True)])
write('integration.json',identity)
write('office.json',dict(bindings=[dict(identity,profiles=['default'])],api_keys={'default':key},port=8642,profile_control_socket='/tenant/sockets/control/broker.sock',media_root='/tenant/state/media'))
# JSON is valid YAML. The fresh profile has no provider auth and no configured messaging channel.
config=dict(model={'default':'openai/gpt-4.1-mini','provider':'openrouter'},max_turns=40,auth={'adopt_external_logins':False},
    terminal={'backend':'local','cwd':'/tenant/workspace'},
    platforms={'api_server':{'enabled':True,'host':'127.0.0.1','port':8642},'whatsapp':{'enabled':False}},
    platform_toolsets={'api_server':['terminal','file','web','skills']},mcp_servers={},
    security={'allow_lazy_installs':False},gateway={'multiplex_profiles':True})
sys.path.insert(0,str(ROOT/'release'))
from backend.whatsapp_defaults import whatsapp_defaults
from backend.agent_behavior import default_soul, install_agent_behavior, behavior_context_limit
config=whatsapp_defaults(config)
config['context_file_max_chars']=behavior_context_limit()
config['display']={'language':'pt'}
(ROOT/'home/config.yaml').write_text(json.dumps(config,indent=2)+'\n')
install_agent_behavior(ROOT/'home', soul=default_soul(args.agent_name, organization_name=args.organization_name))
(ROOT/'home/.env').write_text('API_SERVER_KEY='+key+'\nAPI_SERVER_PORT=8642\nAPI_SERVER_HOST=127.0.0.1\nWHATSAPP_MODE=bot\nWHATSAPP_FORWARD_OWNER_MESSAGES=true\nWHATSAPP_ALLOW_ALL_USERS=true\n')
initialize_empty_store(ROOT/'home')
for mutable in ('home','linux-home','workspace','state','config'):
    path=ROOT/mutable
    for folder,dirs,files in os.walk(path):
        os.chown(folder,UID,GID);os.chmod(folder,0o700)
        for filename in files:
            os.chown(Path(folder)/filename,UID,GID);os.chmod(Path(folder)/filename,0o600)
for path in (profile.run_dir,*(profile.run_dir/name for name in ('control','office','provider','integration','access'))):
    path.mkdir(exist_ok=True);os.chown(path,UID,GID);os.chmod(path,0o750)
# Kernel-enforced egress boundary, evaluated before bridge forwarding accepts.
chain,subnet=profile.chain,str(profile.subnet)
subprocess.run(['iptables','-N',chain],check=False,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
subprocess.run(['iptables','-F',chain],check=True)
for dest in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','169.254.0.0/16','127.0.0.0/8','100.64.0.0/10','179.199.142.221/32'):
    subprocess.run(['iptables','-A',chain,'-d',dest,'-j','REJECT'],check=True)
subprocess.run(['iptables','-A',chain,'-j','RETURN'],check=True)
check=subprocess.run(['iptables','-C','DOCKER-USER','-s',subnet,'-j',chain],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
if check.returncode:subprocess.run(['iptables','-I','DOCKER-USER','1','-s',subnet,'-j',chain],check=True)
# Host INPUT does not pass DOCKER-USER. Block host services, allow only Docker's in-container DNS proxy.
check=subprocess.run(['iptables','-C','INPUT','-s',subnet,'-j','REJECT'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
if check.returncode:subprocess.run(['iptables','-I','INPUT','1','-s',subnet,'-j','REJECT'],check=True)
print('Fresh tenant files and egress isolation installed; no credentials inherited.')
