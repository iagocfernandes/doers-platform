"""Who may see and change each item of the workspace."""
from dataclasses import dataclass
import json

from backend.office_work import identifier
from backend.operations import BrokerError


MAX_ACCESS_MEMBERS = 100
VISIBLE = '(acl.id IS NULL OR EXISTS (SELECT 1 FROM json_each(acl.readers) WHERE value=?))'


def live(alias):
    """What is in the trash exists for nobody until somebody brings it back."""
    return f'NOT EXISTS (SELECT 1 FROM office_workspace_trash gone WHERE gone.id={alias}.id)'


@dataclass(frozen=True)
class WorkspaceAccess:
    readers: frozenset
    editors: frozenset

    @classmethod
    def parse(cls, value):
        if not isinstance(value, dict) or value.keys() != {'readers', 'editors'}:
            raise BrokerError('invalid_change', 400)
        members = []
        for key in ('readers', 'editors'):
            ids = value[key]
            if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_ACCESS_MEMBERS:
                raise BrokerError('invalid_change', 400)
            allowed = frozenset(identifier(actor) for actor in ids)
            if len(allowed) != len(ids):
                raise BrokerError('invalid_change', 400)
            members.append(allowed)
        readers, editors = members
        if not editors <= readers:
            raise BrokerError('invalid_change', 400)
        return cls(readers, editors)

    def within(self, other):
        """The people of this access who are also in the other one, or None when nobody would be left to change the item."""
        if other is None:
            return self
        readers, editors = self.readers & other.readers, self.editors & other.editors
        return WorkspaceAccess(readers, editors) if editors else None

    def value(self):
        return {'readers': sorted(self.readers), 'editors': sorted(self.editors)}


def require_compatible(access, target, *, edit=False):
    """A link or parent must be visible to the resource's entire audience."""
    if target is not None and (access is None or not access.readers <= target.readers
                               or edit and not access.editors <= target.editors):
        raise BrokerError('workspace_access_conflict', 409)


class OfficeWorkspaceAccess:
    def __init__(self, db):
        self.db = db
        self.db.execute('''CREATE TABLE IF NOT EXISTS office_workspace_access (
            kind TEXT NOT NULL, id TEXT NOT NULL, readers TEXT NOT NULL, editors TEXT NOT NULL,
            PRIMARY KEY (kind, id))''')

    def get(self, kind, resource_id):
        row = self.db.execute('SELECT readers,editors FROM office_workspace_access WHERE kind=? AND id=?',
                              (kind, resource_id)).fetchone()
        return WorkspaceAccess(*(frozenset(json.loads(value)) for value in row)) if row is not None else None

    @staticmethod
    def for_create(context, body, parent=None):
        access = WorkspaceAccess.parse(body['access']) if 'access' in body else parent
        require_compatible(access, parent, edit=True)
        if access is not None and context[2] not in access.editors:
            raise BrokerError('workspace_access_conflict', 409)
        return access

    def add(self, kind, resource_id, access):
        if access is not None:
            self.db.execute('INSERT INTO office_workspace_access VALUES (?,?,?,?)',
                            (kind, resource_id, json.dumps(sorted(access.readers)), json.dumps(sorted(access.editors))))

    def change(self, kind, resource_id, access):
        self.db.execute('DELETE FROM office_workspace_access WHERE kind=? AND id=?', (kind, resource_id))
        self.add(kind, resource_id, access)

    @staticmethod
    def can_read(context, access):
        return access is None or context[2] in access.readers

    @staticmethod
    def require_edit(context, access):
        if not OfficeWorkspaceAccess.can_read(context, access):
            raise BrokerError('not_found', 404)
        if access is not None and context[2] not in access.editors:
            raise BrokerError('workspace_access_read_only', 403)

    @staticmethod
    def metadata(context, access):
        if access is None:
            return {}
        alone = {'private': True} if access.readers == {context[2]} else {}
        return alone | {'restricted': True, 'can_edit': context[2] in access.editors}
