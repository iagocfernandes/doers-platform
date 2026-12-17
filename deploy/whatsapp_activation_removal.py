"""Read only the native structured removal event from a bounded tail of the official bridge log."""
import json
import os
import stat

from deploy.whatsapp_native_pairing_cutover import MAX_DRAIN_AGE, need, safe_absolute


def removed_at(path, uid, handoff, queue_observation, now):
    descriptor = os.open(safe_absolute(path), os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(descriptor, 'rb') as stream:
        info = os.fstat(stream.fileno())
        need(stat.S_ISREG(info.st_mode) and info.st_uid == uid and not info.st_mode & 0o022,
             'bridge_log_unverified')
        need([info.st_dev, info.st_ino] == queue_observation['bridge_log_identity'], 'bridge_log_rotated')
        start = queue_observation['bridge_log_offset']
        need(0 <= start <= info.st_size <= start + 8 * 1024 * 1024, 'bridge_log_interval_unverified')
        stream.seek(start)
        lines = stream.read(info.st_size - start).split(b'\n')
    # Only complete newline-delimited JSON emitted by Baileys/pino is evidence.
    for line in reversed(lines[:-1]):
        if len(line) > 32768 or not line.startswith(b'{'):
            continue
        try:
            row = json.loads(line)
        except (TypeError, ValueError, RecursionError):
            continue
        if not isinstance(row, dict) or type(row.get('pid')) is not int or row['pid'] != queue_observation['bridge_pid']:
            continue
        reason = row.get('reasonNode')
        if not isinstance(reason, dict) or reason.get('tag') != 'conflict' or not isinstance(reason.get('attrs'), dict) or reason['attrs'].get('type') != 'device_removed':
            continue
        node = row.get('fullErrorNode')
        if not isinstance(node, dict) or node.get('tag') != 'stream:error' or not isinstance(node.get('attrs'), dict) or node['attrs'].get('code') != '401':
            continue
        if not isinstance(node.get('content'), list) or reason not in node['content']:
            continue
        if type(row.get('time')) is not int:
            continue
        event = row['time'] // 1000
        if (handoff['attempt_started_at'] <= event <= now and
                0 <= event - queue_observation['bridge_queue_observed_at'] <= MAX_DRAIN_AGE):
            return event
    raise ValueError('correlated_device_removed_event_unconfirmed')
