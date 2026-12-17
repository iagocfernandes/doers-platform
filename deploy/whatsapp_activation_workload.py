"""Read-only, WAL-aware admission checks for the original Steve gateway."""
from contextlib import contextmanager
from datetime import datetime
import json
import os
import re
from pathlib import Path
import sqlite3
import stat
import time

from deploy.whatsapp_native_pairing_cutover import need, safe_absolute, secure_regular

STEVE_HOME = Path('/srv/doers/steve')
OFFICE = Path('/srv/doers/platform/office/actions.sqlite')
BINDING = ('f962982e-bb37-4799-9313-237e7f0a62fa', 'ba3b1d33-14d9-4b60-b155-5f915c1dc08c')
STOP_LEAD_SECONDS = 3


@contextmanager
def database(path, uid):
    for entry in (path, Path(str(path) + '-shm'), Path(str(path) + '-wal'), Path(str(path) + '-journal')):
        safe_absolute(entry)
        if entry == path or entry.exists():
            info = entry.lstat()
            need(stat.S_ISREG(info.st_mode) and info.st_uid == uid and not info.st_mode & 0o022,
                 'work_database_metadata_invalid')
    url = path.as_uri() + '?mode=ro'
    sidecars = [Path(str(path) + suffix) for suffix in ('-shm', '-wal', '-journal')]

    def generation():
        info = path.lstat()
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    cold_generation = None
    db = sqlite3.connect(url, uri=True, timeout=1)
    try:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA trusted_schema=OFF')
        try:
            db.execute('BEGIN')
            db.execute('SELECT rootpage FROM sqlite_schema LIMIT 1').fetchone()
        except sqlite3.OperationalError as error:
            # Cold WAL-mode databases on a read-only mount cannot create their first shm file.
            # Never use immutable reads over a live WAL: require an unchanged checkpointed file
            # with no sidecars both before and after the read, otherwise discard this attempt.
            if getattr(error, 'sqlite_errorcode', 0) & 0xff != sqlite3.SQLITE_READONLY:
                raise
            db.close()
            need(not any(os.path.lexists(entry) for entry in sidecars), 'work_database_busy')
            cold_generation = generation()
            db = sqlite3.connect(url + '&immutable=1', uri=True, timeout=1)
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('BEGIN')
        deadline = time.monotonic() + 3
        db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 2000)
        yield db
        if cold_generation:
            need(cold_generation == generation() and not any(os.path.lexists(entry) for entry in sidecars),
                 'work_database_changed')
    finally:
        db.close()


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    need(parsed.tzinfo is not None, 'timestamp_unverified')
    return parsed.timestamp()


class Workload:
    def __init__(self, home=STEVE_HOME, office=OFFICE, *, uid=999, clock=time.time):
        self.home, self.office, self.uid, self.clock = home, office, uid, clock

    def profiles(self, values):
        need(isinstance(values, list) and 0 < len(values) <= 256 and
             all(isinstance(value, str) and re.fullmatch('[a-z0-9][a-z0-9_-]{0,63}', value)
                 for value in values) and 'default' in values and len(set(values)) == len(values),
             'served_profiles_unverified')
        return sorted(values)

    def check(self, profiles, *, before_stop=False):
        horizon = self.clock() + (STOP_LEAD_SECONDS if before_stop else 0)
        with database(self.office, self.uid) as db:
            # Office runs and scheduled work can target any profile of this gateway.
            row = db.execute("""SELECT 1 FROM office_runs r JOIN office_conversations c
                ON c.id=r.conversation WHERE c.organization=? AND c.agent=? AND
                r.status NOT IN ('completed','failed','cancelled','interrupted') LIMIT 1""", BINDING)
            need(row.fetchone() is None, 'office_run_pending')
            row = db.execute("""SELECT 1 FROM office_work_executions WHERE organization=? AND agent=?
                AND state NOT IN ('completed','failed','cancelled','interrupted','superseded')
                AND (state!='pending' OR execute_at IS NULL OR execute_at<=?) LIMIT 1""", (*BINDING, horizon))
            need(row.fetchone() is None, 'office_execution_pending')
        for profile in self.profiles(profiles):
            home = self.home if profile == 'default' else self.home / 'profiles' / profile
            info = safe_absolute(home).stat()
            need(stat.S_ISDIR(info.st_mode) and info.st_uid == self.uid and not info.st_mode & 0o022,
                 'cron_home_unverified')
            inbox = home / 'state' / 'whatsapp-access.sqlite'
            if any(os.path.lexists(str(inbox) + s) for s in ('', '-wal', '-shm', '-journal')):
                with database(inbox, self.uid) as db:
                    row = db.execute("SELECT 1 FROM wa_inbox WHERE state IS NULL OR state NOT IN ('delivered','failed','revoked','interrupted','access_updated','access_updated_delivery_unconfirmed') LIMIT 1")
                    need(row.fetchone() is None, 'whatsapp_inbox_pending')
            self.cron(home / 'cron', profile == 'default', horizon, before_stop)

    def cron(self, directory, required, horizon, before_stop):
        safe_absolute(directory)
        if not required and not os.path.lexists(directory):
            return
        info = directory.stat()
        need(stat.S_ISDIR(info.st_mode) and info.st_uid == self.uid and not info.st_mode & 0o022,
             'cron_directory_unverified')
        jobs = safe_absolute(directory / 'jobs.json')
        if required or os.path.lexists(jobs):
            value = json.loads(secure_regular(jobs, self.uid, maximum=8 * 1024 * 1024))
            need(isinstance(value, dict) and isinstance(value.get('jobs'), list), 'cron_jobs_unverified')
            for job in value['jobs']:
                need(isinstance(job, dict) and type(job.get('enabled', True)) is bool, 'cron_jobs_unverified')
                claim = job.get('fire_claim')
                if claim:
                    need(isinstance(claim, dict) and isinstance(claim.get('at'), str)
                         and self.clock() - timestamp(claim['at']) >= 300, 'cron_job_claimed')
                need(not job.get('run_claim'), 'cron_job_claimed')
                if job.get('enabled', True):
                    need(isinstance(job.get('next_run_at'), str), 'cron_job_due')
                    due_at = timestamp(job['next_run_at'])
                    # Native external drain fences new chat turns. Cron stops gracefully on SIGTERM;
                    # active claims and ledgers are reread on both sides of that stop.
                    need(not before_stop or due_at > horizon, 'cron_job_due')
        queries = (
            ('executions.db', """SELECT 1 FROM executions WHERE handoff_pending!=0 OR status NOT IN
             ('completed','failed','cancelled','unknown','missed') LIMIT 1""", 'cron_execution_pending'),
            ('deliveries.db', """SELECT 1 FROM deliveries WHERE status NOT IN
             ('delivered','failed','suppressed','unknown') LIMIT 1""", 'cron_delivery_pending'),
        )
        for name, query, code in queries:
            path = directory / name
            if required or any(os.path.lexists(str(path) + suffix) for suffix in ('', '-wal', '-shm', '-journal')):
                with database(path, self.uid) as db:
                    need(db.execute(query).fetchone() is None, code)
