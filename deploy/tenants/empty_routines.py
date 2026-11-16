"""Initialize a genuinely new cron registry without replacing any existing store."""
import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import secrets


def initialize_empty_store(home):
    home=Path(home)
    cron=home/'cron'
    if home.is_symlink() or home.resolve()!=home or cron.is_symlink():raise ValueError('Invalid cron root')
    cron.mkdir(mode=0o700,exist_ok=True)
    store=cron/'jobs.json'
    if store.exists() or store.is_symlink():return False
    # Existing recovery files mean the missing primary store requires investigation.
    if list(cron.glob('jobs*.json*')):raise ValueError('Cron recovery store exists')
    lock=cron/'.jobs.lock'
    if lock.is_symlink():raise ValueError('Invalid cron lock')
    descriptor=os.open(lock,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(descriptor,'r+') as stream:
        fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        temporary=cron/('.empty-registry-'+secrets.token_hex(8))
        try:
            descriptor=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(descriptor,'w') as output:
                json.dump({'jobs':[],'updated_at':datetime.now(timezone.utc).isoformat()},output)
                output.write('\n');output.flush();os.fsync(output.fileno())
            try:os.link(temporary,store,follow_symlinks=False)
            except FileExistsError:return False
            return True
        finally:
            if temporary.exists():temporary.unlink()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    home=Path('/srv/doers/tenants/gustavo/home')
    if home.is_symlink() or home.stat().st_uid!=22001:raise ValueError('Invalid tenant home')
    if not args.apply:
        print('registry_exists', (home/'cron/jobs.json').exists());return
    if os.geteuid()==0:os.setgroups([]);os.setgid(987);os.setuid(22001)
    if os.geteuid()!=22001:raise ValueError('Invalid tenant identity')
    print('empty_registry_created',initialize_empty_store(home))

if __name__=='__main__':main()
