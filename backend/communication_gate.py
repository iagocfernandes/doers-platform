"""Pilot gate shared by the authenticated panel and the local fixture."""

import os
from uuid import UUID

from backend.platform import failure


def communication_pilot_enabled(organization_id, *, default=''):
    entries = os.environ.get('DOERS_CONVERSATIONS_PILOT_ORGS', default)
    for entry in entries.split(','):
        try:
            if str(UUID(entry.strip())) == organization_id:
                return True
        except ValueError:
            continue
    return False


def require_communication_pilot(organization_id, *, default=''):
    if not communication_pilot_enabled(organization_id, default=default):
        raise failure(404, 'module_disabled', 'Comunicação indisponível neste espaço.')
