"""Local Steve handoff guards; requires explicit phase, never starts a remote gateway."""
import sys,json,os,sqlite3,copy
from pathlib import Path

root=Path(__file__).resolve().parents[1]
home=Path.home()/'.hermes'
os.environ['HERMES_HOME']=str(home)
sys.path.insert(0,str(home/'hermes-agent'))
import hermes_bootstrap
from hermes_cli.gateway_lifecycle_guards import live_work
from gateway.drain_control import write_drain_request,clear_drain_request
from hermes_yaml import safe_load,safe_dump
backup=root/'.local'/'steve-handoff'

def work():
 value=live_work(home)
 if value is None:raise SystemExit('Gateway did not answer; refusing changes.')
 return len(value.get('active_work') or []),int(value.get('active_agents') or 0)
def pending():
 p=home/'cron/deliveries.db'
 if not p.exists():return 0
 with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as db:
  return db.execute("select count(*) from deliveries where status in ('pending','delivering')").fetchone()[0]
def atomic(path,raw):
 temp=path.with_name(path.name+'.handoff-tmp');temp.write_bytes(raw);temp.chmod(0o600);os.replace(temp,path)
phase=sys.argv[1] if len(sys.argv)>1 else 'inspect'
if phase=='inspect':print({'active_work':work(),'pending_deliveries':pending()})
elif phase=='drain':
 write_drain_request(principal='doers-steve-vps-migration',suppress_notification=True,home=home)
 print('Temporary fleet drain requested, no jobs interrupted.')
elif phase=='fence':
 if any(work()) or pending():raise SystemExit('Active work/deliveries; refusing fence.')
 backup.mkdir(mode=0o700,parents=True,exist_ok=True)
 for src,name in [(home/'config.yaml','config.yaml'),(home/'cron/jobs.json','jobs.json')]:
  dest=backup/name
  if dest.exists():raise SystemExit('Handoff backup already exists; review before retry.')
  dest.write_bytes(src.read_bytes());dest.chmod(0o600)
 from cron.jobs import pause_job
 jobs=json.loads((home/'cron/jobs.json').read_text())['jobs']
 enabled=[j['id'] for j in jobs if j.get('enabled',True)]
 for job_id in enabled:
  if pause_job(job_id,reason='Transferred to dedicated Steve VPS') is None:raise SystemExit('Unknown job; abort.')
 before=safe_load((home/'config.yaml').read_text());desired=copy.deepcopy(before)
 platforms=desired.setdefault('platforms',{})
 for channel in ('whatsapp','slack'):
  platforms.setdefault(channel,{})['enabled']=False
  if isinstance(desired.get('gateway',{}).get(channel),dict):desired['gateway'][channel]['enabled']=False
 raw=safe_dump(desired,sort_keys=False).encode()
 if safe_load(raw)!=desired:raise SystemExit('YAML roundtrip mismatch.')
 atomic(home/'config.yaml',raw)
 print({'jobs_paused':len(enabled),'main_channels_disabled':['whatsapp','slack'],'restart_required':True})
elif phase=='clear-drain':
 clear_drain_request(home=home);print('Temporary fleet drain cleared.')
elif phase=='restore':
 if any(work()) or pending():raise SystemExit('Active work/deliveries; refusing restore.')
 for name,path in [('config.yaml',home/'config.yaml'),('jobs.json',home/'cron/jobs.json')]:atomic(path,(backup/name).read_bytes())
 print('Original main configuration/jobs restored; restart required. Remote Steve must be stopped first.')
else:raise SystemExit('Unknown phase.')
