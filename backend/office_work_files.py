"""Task-owned PDF uploads. Private chat media never grants task file access."""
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

MAX_TASK_FILES = 50
MAX_TASK_BYTES = MAX_ACTOR_BYTES


class OfficeWorkFiles:
    def __init__(self, office):
        self.office, self.db = office, office.db
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS office_work_files (
              media_id TEXT PRIMARY KEY, work_id TEXT NOT NULL, finalized REAL);
            CREATE INDEX IF NOT EXISTS office_work_files_task ON office_work_files(work_id);
            CREATE TABLE IF NOT EXISTS office_work_execution_files (
              execution_id TEXT NOT NULL, media_id TEXT NOT NULL,
              PRIMARY KEY(execution_id,media_id));
        ''')

    def metadata(self, row):
        return self.office.media.metadata(row) | {'uploaded_by': row['actor'], 'created_at': iso(row['created']),
                                                 'finalized_at': iso(row['finalized']) if row['finalized'] else None}

    def owned(self, context, work_id, file_id, upload=False):
        self.office.work_registry.owned(context, work_id)
        row = self.db.execute('''SELECT m.*,f.finalized FROM office_work_files f JOIN office_media m ON m.id=f.media_id
            WHERE f.work_id=? AND m.id=? AND m.organization=? AND m.agent=? AND m.storage_scope='work' ''',
            (work_id, identifier(file_id), *context[:2])).fetchone()
        if row is None or ((upload or row['finalized'] is None) and row['actor'] != context[2]):
            raise BrokerError('not_found', 404)
        return row

    def response(self, row):
        return {'file': self.metadata(row), 'chunk_size': CHUNK_SIZE}

    def expire_pending(self, context):
        # Only abandoned uploads expire. Finalized files and document/execution
        # references remain durable; cleanup is bounded inside the begin transaction.
        rows = self.db.execute('''SELECT m.id FROM office_media m JOIN office_work_files f ON f.media_id=m.id
            WHERE m.organization=? AND m.agent=? AND m.actor=? AND m.storage_scope='work'
              AND f.finalized IS NULL AND m.status IN ('uploading','ready','discarded') AND m.created<?
            ORDER BY CASE WHEN m.status='discarded' THEN 1 ELSE 0 END,m.created,m.id LIMIT 100''',
            (*context, time.time() - 86400)).fetchall()
        for row in rows:
            self.db.execute('DELETE FROM office_media_chunks WHERE media=?', (row['id'],))
            self.db.execute('DELETE FROM office_work_files WHERE media_id=?', (row['id'],))
            self.db.execute('DELETE FROM office_media WHERE id=?', (row['id'],))

    def begin(self, context, work_id, body):
        if not isinstance(body, dict) or set(body) != {'filename', 'mime_type', 'size_bytes', 'sha256', 'idempotency_key'}:
            raise BrokerError('invalid_change', 400)
        if file_metadata(body['filename'], body['mime_type']) != 'application/pdf':
            raise BrokerError('unsupported_media_type', 415)
        size, sha = body['size_bytes'], body['sha256']
        if type(size) is not int or not 1 <= size <= MAX_FILE_SIZE:
            raise BrokerError('media_size_limit', 413)
        if not isinstance(sha, str) or not re.fullmatch('[a-f0-9]{64}', sha):
            raise BrokerError('invalid_change', 400)
        scope = ':'.join(('work', *context, identifier(work_id), identifier(body['idempotency_key'])))
        digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.office.work_registry.owned(context, work_id)
            self.expire_pending(context)
            replay = self.db.execute('SELECT * FROM office_media WHERE scope=?', (scope,)).fetchone()
            if replay:
                if replay['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                file_id = replay['id']
            else:
                self.office.media.check_quota(context, size)
                total, count = self.db.execute('''SELECT coalesce(sum(m.size),0),count(*) FROM office_media m
                    JOIN office_work_files f ON f.media_id=m.id WHERE f.work_id=? AND m.status<>'discarded' ''', (work_id,)).fetchone()
                if total + size > MAX_TASK_BYTES or count >= MAX_TASK_FILES:
                    raise BrokerError('media_quota', 429)
                file_id = str(uuid4())
                self.db.execute('''INSERT INTO office_media
                    (id,organization,agent,actor,filename,mime,size,sha256,status,created,scope,digest,storage_scope)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                    (file_id, *context, body['filename'], 'application/pdf', size, sha, 'uploading', time.time(), scope, digest, 'work'))
                self.db.execute('INSERT INTO office_work_files VALUES(?,?,NULL)', (file_id, work_id))
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        return self.response(self.owned(context, work_id, file_id, upload=True))

    def write(self, operation, context, work_id, file_id, body):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            row = self.owned(context, work_id, file_id, upload=True)
            if operation == 'chunk':
                self.office.media.chunk(row, body, _in_transaction=True)
            elif operation == 'complete':
                if row['status'] == 'discarded':
                    raise BrokerError('media_incomplete', 409)
                self.office.media.complete(row, body)
                if row['finalized'] is None:
                    self.db.execute("UPDATE office_media SET status='attached' WHERE id=?", (file_id,))
                    self.db.execute('UPDATE office_work_files SET finalized=? WHERE media_id=?', (time.time(), file_id))
                    task = self.office.work_registry.owned(context, work_id)
                    self.office.work_registry.audit(context, work_id, 'file', 'upload', task['revision'])
            elif operation == 'discard':
                if not isinstance(body, dict) or body:
                    raise BrokerError('invalid_change', 400)
                if row['finalized'] is not None:
                    raise BrokerError('media_already_attached', 409)
                self.db.execute('DELETE FROM office_media_chunks WHERE media=?', (file_id,))
                self.db.execute("UPDATE office_media SET status='discarded',received=0 WHERE id=?", (file_id,))
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        return self.response(self.owned(context, work_id, file_id, upload=True))

    def listing(self, context, work_id, limit=50, offset=0):
        task = self.office.work_registry.owned(context, work_id)
        if type(limit) is not int or not 1 <= limit <= 50 or type(offset) is not int or not 0 <= offset <= MAX_OFFSET:
            raise BrokerError('invalid_change', 400)
        query = '''FROM office_work_files f JOIN office_media m ON m.id=f.media_id
            WHERE f.work_id=? AND m.organization=? AND m.agent=? AND m.storage_scope='work'
              AND m.status='attached' AND f.finalized IS NOT NULL'''
        args = (work_id, *context[:2])
        total = self.db.execute('SELECT count(*) ' + query, args).fetchone()[0]
        rows = self.db.execute('SELECT m.*,f.finalized ' + query + ' ORDER BY f.finalized,m.id LIMIT ? OFFSET ?', (*args, limit, offset)).fetchall()
        more = offset + len(rows) < total
        return {'work_id': work_id, 'revision': task['revision'], 'files': [self.metadata(row) for row in rows],
                'total': total, 'limit': limit, 'offset': offset, 'has_more': more,
                'next_offset': offset + len(rows) if more else None, 'capabilities': {'upload_files': True}}

    def validate_document(self, context, work_id, document):
        ids = file_ids(document)
        if len(ids) > MAX_TASK_FILES:
            raise BrokerError('media_size_limit', 413)
        rows = [self.owned(context, work_id, file_id) for file_id in ids]
        if any(row['finalized'] is None or row['status'] != 'attached' or row['mime'] != 'application/pdf' for row in rows):
            raise BrokerError('media_incomplete', 409)
        return rows

    def snapshot_execution(self, context, work_id, execution_id, document):
        for row in self.validate_document(context, work_id, document):
            self.db.execute('INSERT INTO office_work_execution_files VALUES(?,?)', (execution_id, row['id']))

    def request(self, operation, context, **kwargs):
        if operation == 'office_work_files_list' and 'work_id' in kwargs and not set(kwargs) - {'work_id', 'limit', 'offset'}:
            return self.listing(context, **kwargs)
        if operation == 'office_work_files_begin' and set(kwargs) == {'work_id', 'body'}:
            return self.begin(context, **kwargs)
        if operation == 'office_work_file_info' and set(kwargs) == {'work_id', 'file_id'}:
            return self.response(self.owned(context, **kwargs))
        for action in ('chunk', 'complete', 'discard'):
            if operation == 'office_work_file_' + action and set(kwargs) == {'work_id', 'file_id', 'body'}:
                return self.write(action, context, **kwargs)
        if operation == 'office_work_file_download' and {'work_id', 'attachment_id'} <= set(kwargs) and not set(kwargs) - {'work_id', 'attachment_id', 'offset'}:
            row = self.owned(context, kwargs['work_id'], kwargs['attachment_id'])
            if row['finalized'] is None or row['status'] != 'attached':
                raise BrokerError('media_incomplete', 409)
            return self.office.media.download(row, kwargs.get('offset', 0))
        raise BrokerError('invalid_change', 400)
