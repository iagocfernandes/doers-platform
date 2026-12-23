"""Check the active owner of one provisioned Chief without a Supabase service key."""

import http.client
import json
import os
from pathlib import Path
import re
import stat
from uuid import UUID


_SCOPE_FIELDS = ('organization_id', 'agent_id', 'actor_id')
_CONFIG_FIELDS = {*_SCOPE_FIELDS, 'supabase_url', 'publishable_key', 'probe_token'}
_MAX_CONFIG = 4096


class ChiefOwnerMembership:
    def __init__(self, config):
        if (not isinstance(config, dict) or set(config) != _CONFIG_FIELDS
                or not all(isinstance(value, str) for value in config.values())):
            raise ValueError('Invalid Chief membership configuration')
        self.scope = tuple(config[name] for name in _SCOPE_FIELDS)
        try:
            if not all(str(UUID(value)) == value for value in self.scope):
                raise ValueError
        except (ValueError, TypeError, AttributeError) as error:
            raise ValueError('Invalid Chief membership identity') from error
        host = re.fullmatch(r'https://([a-z0-9]{20}\.supabase\.co)/?', config['supabase_url'])
        if (host is None
                or not re.fullmatch(r'[A-Za-z0-9_\-.]{20,800}', config['publishable_key'])
                or not re.fullmatch(r'[a-f0-9]{64}', config['probe_token'])):
            raise ValueError('Invalid Chief membership endpoint or credential')
        self.host = host[1]
        self.publishable_key = config['publishable_key']
        self.body = json.dumps({
            'probe_token': config['probe_token'],
            **{f'target_{field}': config[field] for field in _SCOPE_FIELDS},
        }).encode()

    @classmethod
    def from_file(cls, path):
        path = Path(path)
        if not path.is_absolute():
            raise ValueError('Chief membership configuration requires an absolute path')
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, 'rb') as stream:
            metadata = os.fstat(stream.fileno())
            if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != 0
                    or stat.S_IMODE(metadata.st_mode) not in (0o400, 0o440)
                    or not 0 < metadata.st_size <= _MAX_CONFIG or metadata.st_nlink != 1):
                raise ValueError('Untrusted Chief membership configuration')
            raw = stream.read(_MAX_CONFIG + 1)
        if len(raw) > _MAX_CONFIG:
            raise ValueError('Invalid Chief membership configuration size')
        return cls(json.loads(raw))

    def __call__(self, organization_id, agent_id, actor_id):
        if (organization_id, agent_id, actor_id) != self.scope:
            return False
        connection = http.client.HTTPSConnection(self.host, timeout=1.5)
        try:
            connection.request('POST', '/rest/v1/rpc/chief_whatsapp_owner_active', body=self.body, headers={
                'apikey': self.publishable_key,
                'Content-Type': 'application/json',
                'Accept': 'application/json',
                'Cache-Control': 'no-store',
            })
            response = connection.getresponse()
            return response.status == 200 and response.read(6) in (b'true', b'true\n')
        except (OSError, http.client.HTTPException, ValueError):
            return False
        finally:
            connection.close()
