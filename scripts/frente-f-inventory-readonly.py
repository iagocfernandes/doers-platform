#!/usr/bin/env python3
"""Read-only parity for the broker's current Hermes context; no cron helpers.

Run in the broker's Python, cwd, environment and profile home, with the candidate
repository and Hermes source on PYTHONPATH. No names, content or destinations are
printed. The audit hook blocks writes, subprocesses and network in this process.
"""
import os
import sys
sys.dont_write_bytecode = True


def read_only(event, args):
    if event == 'open':
        mode = args[1] if len(args) > 1 else None
        flags = args[2] if len(args) > 2 else 0
        if ((isinstance(mode, str) and any(c in mode for c in 'wax+')) or
                (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))):
            raise PermissionError('read-only audit')
    if event.startswith(('socket.', 'subprocess.', 'os.exec', 'os.spawn', 'os.system',
                         'os.remove', 'os.rename', 'os.mkdir', 'os.rmdir', 'os.symlink',
                         'os.link', 'os.chmod', 'os.chown', 'os.truncate')):
        raise PermissionError('read-only audit')

sys.addaudithook(read_only)


def main():
    import json
    import secrets
    from collections import Counter
    from pathlib import Path
    from backend.inventory_parity import compare_rows
    from backend.hermes import HermesReader
    from backend.processes import process_payload
    from tools.skills_tool import find_all_skills

    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_absolute():
        raise ValueError('expected absolute profile home')
    home = Path(sys.argv[1])
    if not os.environ.get('HERMES_HOME') or Path(os.environ['HERMES_HOME']).resolve() != home.resolve():
        raise ValueError('profile home mismatch')
    secret = secrets.token_bytes(32)
    native_rows = find_all_skills(skip_disabled=True)
    active_rows = find_all_skills(skip_disabled=False)
    native = [x['name'] for x in native_rows]
    active = {x['name'] for x in active_rows}
    if len(active) != len(active_rows) or not active.issubset(native):
        raise ValueError('invalid active inventory')
    projected = process_payload(home)
    skills = compare_rows(((x, x in active) for x in native),
                          ((x['source_identifier'], x['enabled']) for x in projected['processes']), secret)
    skills.update(source='find_all_skills', candidate_source=projected['source'],
                  candidate_coverage=projected['coverage'], omitted=projected.get('omitted'),
                  native_active=len(active))
    reader = HermesReader(home)
    jobs, _ = reader._read_store()
    rows = [reader._routine(job) for job in jobs]
    # Compare the raw state and enabled flag; normalization is reported separately.
    cron = compare_rows(((x['id'], (x.get('enabled', True), x.get('state') or None)) for x in jobs),
                        ((x['id'], (x['enabled'], x['source_state'])) for x in rows), secret)
    def state_label(value):
        known = {'scheduled', 'paused', 'completed', 'cancelled', 'error', 'inconsistent'}
        return value if value in known else ('unset' if not value else 'other')
    cron.update(source='jobs.json', source_states=dict(Counter(state_label(x.get('state')) for x in jobs)),
                candidate_states=dict(Counter(state_label(x['state']) for x in rows)))
    print(json.dumps({'skills': skills, 'routines': cron}, sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Exception text may contain profile paths or content.
        print('inventory unavailable: ' + type(error).__name__, file=sys.stderr)
        raise SystemExit(1)
