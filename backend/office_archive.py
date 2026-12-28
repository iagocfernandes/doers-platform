"""Conversations a person puts away or deletes. Nothing here changes what the agent learned or the tasks."""
import json
import shutil
import time

from backend.operations import BrokerError

TERMINAL = ('completed', 'failed', 'cancelled', 'interrupted')
# What a run leaves behind that only its conversation shows.
RUN_TABLES = ('office_result_reviews', 'office_session_checks', 'office_run_activity', 'office_run_activity_cursors',
              'office_run_activity_sync', 'office_work_turn_context', 'office_run_efforts', 'office_run_models',
              'office_run_defaults', 'office_response_models', 'office_run_steers', 'office_run_steer_items', 'office_run_step_details',
              'office_chat_work_authority')
FORGET_SECONDS = 4
CONVERSATION_TABLES = ('office_meeting_closures', 'office_session_heads', 'office_conversation_models', 'office_conversation_efforts')


class OfficeArchive:
    def __init__(self, office):
        self.office, self.db = office, office.db
        # Hermes may be away when a conversation is deleted: what it still keeps waits here.
        self.db.execute('''CREATE TABLE IF NOT EXISTS office_session_removals (
            profile TEXT NOT NULL, session TEXT NOT NULL, tries INTEGER NOT NULL DEFAULT 0, next_try REAL NOT NULL,
            PRIMARY KEY(profile,session))''')

    def _idle(self, conversation):
        """An unknown outcome is not work in progress: Hermes no longer tells about it."""
        busy = self.db.execute("SELECT 1 FROM office_runs WHERE conversation=? AND status NOT IN ('completed','failed','cancelled','interrupted','unknown')",
                               (conversation,)).fetchone()
        approved = self.db.execute('''SELECT 1 FROM office_work_executions e JOIN office_runs r ON r.id=e.run_id
            WHERE r.conversation=? AND e.state NOT IN ('completed','failed','cancelled','interrupted','superseded')''', (conversation,)).fetchone()
        if busy or approved:
            raise BrokerError('office_busy', 409)

    def archive(self, context, conversation, body):
        if not isinstance(body, dict) or set(body) != {'archived'} or type(body['archived']) is not bool:
            raise BrokerError('invalid_change', 400)
        if body['archived']:
            self._idle(conversation['id'])
        # `updated` stays: brought back, the conversation returns to the place where it was.
        self.db.execute('UPDATE office_conversations SET archived=? WHERE id=?',
                        ((conversation['archived'] or time.time()) if body['archived'] else None, conversation['id']))
        return self.office.snapshot(context) | {'moved': {'id': conversation['id'], 'archived': body['archived']}}

    def delete(self, context, conversation_id, body):
        if body != {}:
            raise BrokerError('invalid_change', 400)
        # The action lock keeps a run of this conversation from moving while it is erased.
        with self.office.action_lock:
            with self.office.lock:
                conversation = self.office._owned(context, conversation_id)
                self._idle(conversation['id'])
                self.db.execute('BEGIN IMMEDIATE')
                try:
                    folders, sessions = self._erase(conversation['id'])
                    self.db.execute('COMMIT')
                except Exception:
                    self.db.execute('ROLLBACK')
                    raise
            self._drop_folders(folders)
        waiting = not self.forget(sessions)
        with self.office.lock:
            return self.office.snapshot(context) | {'deleted': {'id': conversation['id'], 'agent_waiting': waiting}}

    def _erase(self, conversation):
        """What a task delivered is evidence of the task and stays with it; everything else goes."""
        runs = self.db.execute('''SELECT r.*,(EXISTS(SELECT 1 FROM office_work_deliveries d WHERE d.run_id=r.id)
              OR EXISTS(SELECT 1 FROM office_work_executions e WHERE e.run_id=r.id AND e.state='completed')
              OR EXISTS(SELECT 1 FROM office_work_items w WHERE w.result_id=r.id)) AS delivered
            FROM office_runs r WHERE r.conversation=?''', (conversation,)).fetchall()
        known = {(r['profile'], r['native_session']) for r in runs}
        known |= {tuple(row) for row in self.db.execute('SELECT profile,native_session FROM office_session_heads WHERE conversation=?', (conversation,))}
        for row in self.db.execute('''SELECT l.profile,l.session,l.parent FROM office_session_lineage l
                JOIN office_runs r ON r.id=l.run WHERE r.conversation=?''', (conversation,)).fetchall():
            known |= {(row['profile'], row['session']), (row['profile'], row['parent'])}
        # A continuation Hermes told about and nobody confirmed: ours, unless another conversation uses it.
        known |= {tuple(row) for row in self.db.execute('''SELECT r.profile,s.target FROM office_session_checks s JOIN office_runs r ON r.id=s.run
            WHERE r.conversation=? AND s.target IS NOT NULL
              AND NOT EXISTS(SELECT 1 FROM office_runs o WHERE o.profile=r.profile AND o.native_session=s.target AND o.conversation<>r.conversation)
              AND NOT EXISTS(SELECT 1 FROM office_session_heads h WHERE h.profile=r.profile AND h.native_session=s.target AND h.conversation<>r.conversation)
              AND NOT EXISTS(SELECT 1 FROM office_session_lineage l JOIN office_runs o ON o.id=l.run
                WHERE l.profile=r.profile AND s.target IN (l.session,l.parent) AND o.conversation<>r.conversation)''', (conversation,))}
        for profile, session in known:
            self.db.execute('INSERT OR IGNORE INTO office_session_removals(profile,session,next_try) VALUES(?,?,?)', (profile, session, time.time()))
        kept = json.dumps([run['id'] for run in runs if run['delivered']])
        for media in self.db.execute('''SELECT m.id FROM office_media m WHERE (m.conversation=? OR m.conversation IS NULL AND m.target_conversation=?)
                AND NOT EXISTS(SELECT 1 FROM office_messages a WHERE a.id=m.message AND a.run IN (SELECT value FROM json_each(?)))''',
                (conversation, conversation, kept)).fetchall():
            self.db.execute('DELETE FROM office_media_chunks WHERE media=?', (media['id'],))
            self.db.execute('DELETE FROM office_media WHERE id=?', (media['id'],))
        self.db.execute('DELETE FROM office_media_refused WHERE message IN (SELECT id FROM office_messages WHERE conversation=?)', (conversation,))
        for run in runs:
            self.db.execute('DELETE FROM office_session_lineage WHERE run=?', (run['id'],))
            for table in RUN_TABLES:
                self.db.execute(f'DELETE FROM {table} WHERE run=?', (run['id'],))
            self.office.live.texts.pop(run['id'], None)
            if run['delivered']:
                self.db.execute("UPDATE office_runs SET input='',approval=NULL WHERE id=?", (run['id'],))
            else:
                self.db.execute('DELETE FROM office_chat_work_actions WHERE run=?', (run['id'],))
                self.db.execute('DELETE FROM office_runs WHERE id=?', (run['id'],))
        self.db.execute('DELETE FROM office_messages WHERE conversation=? AND (run IS NULL OR run NOT IN (SELECT value FROM json_each(?)))',
                        (conversation, kept))
        for table in CONVERSATION_TABLES:
            self.db.execute(f'DELETE FROM {table} WHERE conversation=?', (conversation,))
        # The emptied row keeps the links of tasks valid and is never shown again.
        self.db.execute("UPDATE office_conversations SET title='',archived=NULL,deleted=? WHERE id=?", (time.time(), conversation))
        return [run['id'] for run in runs], known

    def _drop_folders(self, runs):
        """The working copies of this conversation, by the name the office gave them. Links are not followed."""
        if self.office.media.root is None or not shutil.rmtree.avoids_symlink_attacks:
            return
        for run in runs:
            folder = self.office.media.root / run
            if folder.is_dir() and not folder.is_symlink():
                shutil.rmtree(folder, ignore_errors=True)

    def forget(self, sessions):
        """Ask Hermes to delete the sessions. True when it no longer keeps any of them.

        Whoever asked is waiting: the first one without an answer leaves the others for later, and so does the clock.
        """
        remove, until = getattr(self.office.native, 'remove_session', None), time.monotonic() + FORGET_SECONDS
        for profile, session in sorted(sessions):
            if time.monotonic() > until:
                return False
            try:
                if remove is None:
                    raise BrokerError('native_office_unavailable')
                remove(profile, session)
            except (BrokerError, OSError):
                with self.office.lock:
                    self.db.execute('''UPDATE office_session_removals SET tries=tries+1,next_try=?+min(3600,15*(1<<min(tries,8)))
                        WHERE profile=? AND session=?''', (time.time(), profile, session))
                    self.db.execute('UPDATE office_session_removals SET next_try=max(next_try,?)', (time.time() + 15,))
                return False
            with self.office.lock:
                self.db.execute('DELETE FROM office_session_removals WHERE profile=? AND session=?', (profile, session))
        return True

    def retry(self):
        with self.office.lock:
            due = [tuple(row) for row in self.db.execute(
                'SELECT profile,session FROM office_session_removals WHERE next_try<=? ORDER BY next_try LIMIT 4', (time.time(),))]
        if due:
            self.forget(due)
