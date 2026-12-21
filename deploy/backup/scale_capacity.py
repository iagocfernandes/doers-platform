"""Opt-in local PRE-01 fixture: python3.12 -IB deploy/backup/scale_capacity.py."""
import json
import os
from pathlib import Path
import resource
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
RESERVE = 10 << 30


def run(root):
    low = shutil.disk_usage(root).free
    if low < RESERVE + (2 << 30):
        raise RuntimeError('insufficient free space')
    home = root / 'home'
    work = root / 'check'
    work.mkdir(mode=0o700)
    refs = 40675
    count = 1  # profiles
    targets = []
    for profile in 'ab':
        base = home / 'profiles' / profile
        base.mkdir(parents=True)
        db = sqlite3.connect(base / 'state')
        db.execute('create table marker(value)')
        db.execute('insert into marker values (?)', (profile,))
        db.commit()
        db.close()
        target = base / ('a-é' + 'x' * 155)
        target.write_bytes(profile.encode() * (1 << 20))
        targets.append(target)
        count += 3
    while count < 127461:
        target = targets[count % 2]
        if count < refs + 7:
            os.link(target, target.parent / (f'b{count:06}' + 'x' * 150))
        else:
            (target.parent / f'z{count:06}').touch()
        count += 1
        if not count % 2000:
            low = min(low, shutil.disk_usage(root).free)
            if low < RESERVE + (1 << 30):
                raise RuntimeError('low space')
    manifest = root / 'sources.json'
    manifest.write_text(json.dumps([dict(name='demo', path=str(home), kind='directory', sqlite='auto')]))
    policy = root / 'policy.json'
    policy.write_text(json.dumps({'demo.tar.gz': ['profiles/a/state', 'profiles/b/state']}))
    destination = root / 'copies'
    common = ['--into', work, '--reserve-bytes', str(RESERVE), '--budget-bytes', str(8 << 20)]

    def measure(label, *command, reject=False):
        nonlocal low
        peak = allocated = 0
        start = time.monotonic()
        with subprocess.Popen([sys.executable, '-IB', *command], stdout=subprocess.PIPE) as proc:
            # CLI stdout is one small aggregate. Sample scratch while waiting;
            # wait4 keeps CPU and peak RSS specific to this child.
            while True:
                pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
                if pid:
                    break
                for path in work.iterdir():
                    try:
                        peak = max(peak, path.stat().st_blocks * 512)
                    except FileNotFoundError:
                        pass
                low = min(low, shutil.disk_usage(root).free)
                time.sleep(0.002)
            proc.returncode = os.waitstatus_to_exitcode(status)
            data = proc.stdout.read()
        low = min(low, shutil.disk_usage(root).free)
        assert not list(work.iterdir()) and low > RESERVE
        if reject:
            assert proc.returncode == 1 and not data
        else:
            assert proc.returncode == 0
        report = json.loads(data) if data and label != 'create' else {}
        if destination.exists():
            allocated = sum(f.stat().st_blocks * 512 for f in destination.rglob('*'))
        print(json.dumps(dict(step=label, rss_bytes=usage.ru_maxrss * (1 if sys.platform == 'darwin' else 1024),
                              cpu_s=usage.ru_utime + usage.ru_stime, wall_s=time.monotonic() - start,
                              artifacts_allocated=allocated, scratch_sample_bytes=peak,
                              min_sampled_free=low, report=report)), flush=True)
        return report

    cli = [HERE / 'offsite.py', 'capacity', *common]
    expanded = ['--capacity-class', 'expanded']
    plan = measure('estimate', *cli, *expanded, '--manifest', manifest)
    measure('create', HERE / 'backup.py', '--manifest', manifest, '--destination', destination)
    folder, = destination.iterdir()
    exact = ['--folder', folder, '--sqlite-policy', policy]
    measure('standard-rejected', *cli, *exact, reject=True)
    actual = measure('expanded', *cli, *expanded, *exact)
    assert actual['verified'] and not plan['verified'] and actual['required_sqlite'] == 2
    assert actual['members'] == count + 2 and actual['pax_bytes'] > 16 << 20
    assert actual['files'] == count - 3 - refs
    for key in ('members', 'name_bytes', 'pax_bytes', 'peak_payload_bytes', 'allocation_bytes'):
        assert actual[key] == plan[key], key


if __name__ == '__main__':
    if sys.flags.optimize or sys.version_info[:2] != (3, 12):
        raise RuntimeError('use CPython 3.12 without -O')
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp).resolve())
