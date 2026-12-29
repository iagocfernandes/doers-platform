"""Page/record-owned private attachments, authorized by current workspace access."""
import hashlib
import json
import re
import time
from uuid import uuid4

from backend.office_media import CHUNK_SIZE, MAX_FILE_SIZE, MAX_ACTOR_BYTES, file_metadata
from backend.office_view import iso
from backend.office_work import identifier, MAX_OFFSET
from backend.operations import BrokerError
from backend.work_document import file_ids

MAX_PAGE_FILES = 50
MAX_PAGE_BYTES = MAX_ACTOR_BYTES
SUPPORTED_TYPES = frozenset(('application/pdf', 'application/json', 'image/png', 'image/jpeg'))


class OfficeWorkspaceFiles:
    def __init__(self, office):
        self.office, self.db = office, office.db
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS office_workspace_files (
              media_id TEXT PRIMARY KEY, page_id TEXT NOT NULL, finalized REAL);
            CREATE INDEX IF NOT EXISTS office_workspace_files_page ON office_workspace_files(page_id);
        ''')

    def item(self, context, page_id, *, edit=False):
        access = self.office.workspace_pages.access_to(context, page_id)
        if edit:
            self.office.workspace_access.require_edit(context, access)
        return self.office.workspace_pages.resolve(context, page_id)[0]

    def metadata(self, row):
        return self.office.media.metadata(row) | {'uploaded_by': row['actor'], 'created_at': iso(row['created']),
                                                 'finalized_at': iso(row['finalized']) if row['finalized'] else None}

    def owned(self, context, page_id, file_id, upload=False):
        self.item(context, page_id, edit=upload)
        row = self.db.execute('''SELECT m.*,f.finalized FROM office_workspace_files f JOIN office_media m ON m.id=f.media_id
            WHERE f.page_id=? AND m.id=? AND m.organization=? AND m.agent=? AND m.storage_scope='workspace' ''',
            (page_id, identifier(file_id), *context[:2])).fetchone()
        if row is None or ((upload or row['finalized'] is None) and row['actor'] != context[2]):
            raise BrokerError('not_found', 404)
        return row

    def response(self, row):
        return {'file': self.metadata(row), 'chunk_size': CHUNK_SIZE}

    def expire_pending(self, context):
        # Only abandoned uploads expire. Finalized files and document
        # references remain durable; cleanup is bounded inside the begin transaction.
        rows = self.db.execute('''SELECT m.id FROM office_media m JOIN office_workspace_files f ON f.media_id=m.id
            WHERE m.organization=? AND m.agent=? AND m.actor=? AND m.storage_scope='workspace'
              AND f.finalized IS NULL AND m.status IN ('uploading','ready','discarded') AND m.created<?
            ORDER BY CASE WHEN m.status='discarded' THEN 1 ELSE 0 END,m.created,m.id LIMIT 100''',
            (*context, time.time() - 86400)).fetchall()
        for row in rows:
            self.db.execute('DELETE FROM office_media_chunks WHERE media=?', (row['id'],))
            self.db.execute('DELETE FROM office_workspace_files WHERE media_id=?', (row['id'],))
            self.db.execute('DELETE FROM office_media WHERE id=?', (row['id'],))

    def begin(self, context, page_id, body):
        if not isinstance(body, dict) or set(body) != {'filename', 'mime_type', 'size_bytes', 'sha256', 'idempotency_key'}:
            raise BrokerError('invalid_change', 400)
        mime = file_metadata(body['filename'], body['mime_type'])
        if mime not in SUPPORTED_TYPES:
            raise BrokerError('unsupported_media_type', 415)
        size, sha = body['size_bytes'], body['sha256']
        if type(size) is not int or not 1 <= size <= MAX_FILE_SIZE:
            raise BrokerError('media_size_limit', 413)
        if not isinstance(sha, str) or not re.fullmatch('[a-f0-9]{64}', sha):
            raise BrokerError('invalid_change', 400)
        scope = ':'.join(('workspace', *context, identifier(page_id), identifier(body['idempotency_key'])))
        digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.item(context, page_id, edit=True)
            self.expire_pending(context)
            replay = self.db.execute('SELECT * FROM office_media WHERE scope=?', (scope,)).fetchone()
            if replay:
                if replay['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                file_id = replay['id']
            else:
                self.office.media.check_quota(context, size)
                total, count = self.db.execute('''SELECT coalesce(sum(m.size),0),count(*) FROM office_media m
                    JOIN office_workspace_files f ON f.media_id=m.id WHERE f.page_id=? AND m.status<>'discarded' ''', (page_id,)).fetchone()
                if total + size > MAX_PAGE_BYTES or count >= MAX_PAGE_FILES:
                    raise BrokerError('media_quota', 429)
                file_id = str(uuid4())
                self.db.execute('''INSERT INTO office_media
                    (id,organization,agent,actor,filename,mime,size,sha256,status,created,scope,digest,storage_scope)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                    (file_id, *context, body['filename'], mime, size, sha, 'uploading', time.time(), scope, digest, 'workspace'))
                self.db.execute('INSERT INTO office_workspace_files VALUES(?,?,NULL)', (file_id, page_id))
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        return self.response(self.owned(context, page_id, file_id, upload=True))

    def write(self, operation, context, page_id, file_id, body):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            row = self.owned(context, page_id, file_id, upload=True)
            if operation == 'chunk':
                self.office.media.chunk(row, body, _in_transaction=True)
            elif operation == 'complete':
                if row['status'] == 'discarded':
                    raise BrokerError('media_incomplete', 409)
                self.office.media.complete(row, body)
                if row['finalized'] is None:
                    self.db.execute("UPDATE office_media SET status='attached' WHERE id=?", (file_id,))
                    self.db.execute('UPDATE office_workspace_files SET finalized=? WHERE media_id=?', (time.time(), file_id))
                    item = self.item(context, page_id, edit=True)
                    self.office.work_registry.audit(context, page_id, 'workspace_file', 'upload', item['revision'])
            elif operation == 'discard':
                if not isinstance(body, dict) or body:
                    raise BrokerError('invalid_change', 400)
                if row['finalized'] is not None:
                    raise BrokerError('media_already_attached', 409)
                self.db.execute('DELETE FROM office_media_chunks WHERE media=?', (file_id,))
                self.db.execute("UPDATE office_media SET status='discarded',received=0 WHERE id=?", (file_id,))
            else:
                raise BrokerError('invalid_change', 400)
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        return self.response(self.owned(context, page_id, file_id, upload=True))

    def listing(self, context, page_id, limit=50, offset=0):
        item = self.item(context, page_id)
        access = self.office.workspace_pages.access_to(context, page_id)
        if type(limit) is not int or not 1 <= limit <= 50 or type(offset) is not int or not 0 <= offset <= MAX_OFFSET:
            raise BrokerError('invalid_change', 400)
        query = '''FROM office_workspace_files f JOIN office_media m ON m.id=f.media_id
            WHERE f.page_id=? AND m.organization=? AND m.agent=? AND m.storage_scope='workspace'
              AND m.status='attached' AND f.finalized IS NOT NULL'''
        args = (page_id, *context[:2])
        total = self.db.execute('SELECT count(*) ' + query, args).fetchone()[0]
        rows = self.db.execute('SELECT m.*,f.finalized ' + query + ' ORDER BY f.finalized,m.id LIMIT ? OFFSET ?', (*args, limit, offset)).fetchall()
        more = offset + len(rows) < total
        return {'page_id': page_id, 'revision': item['revision'], 'files': [self.metadata(row) for row in rows],
                'total': total, 'limit': limit, 'offset': offset, 'has_more': more,
                'next_offset': offset + len(rows) if more else None, 'capabilities': {'upload_files': access is None or context[2] in access.editors}}

    def copy(self, context, page_id, copy_id, wanted):
        """Gives a copy of a page its own files, inside the transaction that makes it. Returns the new id of each one."""
        names = {}
        for row in self.db.execute('''SELECT m.id,m.size FROM office_workspace_files f JOIN office_media m ON m.id=f.media_id
                WHERE f.page_id=? AND f.finalized IS NOT NULL AND m.status='attached' AND m.organization=? AND m.agent=?''', (page_id, *context[:2])).fetchall():
            if row['id'] not in wanted:
                continue
            self.office.media.check_quota(context, row['size'])
            names[row['id']], now = str(uuid4()), time.time()
            self.db.execute('''INSERT INTO office_media(id,organization,agent,actor,filename,mime,size,sha256,status,received,created,storage_scope)
                SELECT ?,organization,agent,?,filename,mime,size,sha256,status,received,?,storage_scope FROM office_media WHERE id=?''',
                (names[row['id']], context[2], now, row['id']))
            self.db.execute('INSERT INTO office_media_chunks SELECT ?,offset,data FROM office_media_chunks WHERE media=?', (names[row['id']], row['id']))
            self.db.execute('INSERT INTO office_workspace_files VALUES(?,?,?)', (names[row['id']], copy_id, now))
        return names

    def require_images(self, context, page_id, ids):
        """Images already kept among the files of this page."""
        if page_id is None:
            raise BrokerError('invalid_change', 400)
        for file_id in ids:
            row = self.owned(context, page_id, file_id)
            if row['finalized'] is None or row['status'] != 'attached' or not row['mime'].startswith('image/'):
                raise BrokerError('media_incomplete', 409)

    def validate_document(self, context, page_id, document):
        ids = file_ids(document)
        if len(ids) > MAX_PAGE_FILES:
            raise BrokerError('media_size_limit', 413)
        rows = [self.owned(context, page_id, file_id) for file_id in ids]
        if any(row['finalized'] is None or row['status'] != 'attached' or row['mime'] not in SUPPORTED_TYPES for row in rows):
            raise BrokerError('media_incomplete', 409)
        self.require_images(context, page_id, file_ids(document, ('workspaceImage',)))
        return rows

    def request(self, operation, context, **kwargs):
        if operation == 'office_workspace_files_list' and 'page_id' in kwargs and not set(kwargs) - {'page_id', 'limit', 'offset'}:
            return self.listing(context, **kwargs)
        if operation == 'office_workspace_files_begin' and set(kwargs) == {'page_id', 'body'}:
            return self.begin(context, **kwargs)
        if operation == 'office_workspace_file_info' and set(kwargs) == {'page_id', 'file_id'}:
            return self.response(self.owned(context, **kwargs))
        for action in ('chunk', 'complete', 'discard'):
            if operation == 'office_workspace_file_' + action and set(kwargs) == {'page_id', 'file_id', 'body'}:
                return self.write(action, context, **kwargs)
        if operation == 'office_workspace_file_download' and {'page_id', 'attachment_id'} <= set(kwargs) and not set(kwargs) - {'page_id', 'attachment_id', 'offset'}:
            row = self.owned(context, kwargs['page_id'], kwargs['attachment_id'])
            if row['finalized'] is None or row['status'] != 'attached':
                raise BrokerError('media_incomplete', 409)
            return self.office.media.download(row, kwargs.get('offset', 0))
        raise BrokerError('invalid_change', 400)
