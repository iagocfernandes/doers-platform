import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend.whatsapp_pairing_ticket import (
    inspect_start_ticket, issue_ticket, load_host_secret, load_panel_secret, verify_ticket,
)


class OwnerPairingTicketTests(unittest.TestCase):
    def setUp(self):
        self.scope = (str(uuid4()), str(uuid4()), 'default')
        self.actor, self.key = str(uuid4()), str(uuid4())
        self.secret = bytes(range(32))
        self.now = 1800000000
        self.ticket = issue_ticket(self.secret, self.scope, self.actor, self.key, now=self.now)
        self.nonce = inspect_start_ticket(self.ticket, self.scope, self.actor, self.key, started_at=self.now)
        self.handoff = dict(attempt_token=self.nonce, attempt_started_at=self.now, confirmed_at=self.now + 120)

    def test_ticket_is_bound_to_owner_command_and_single_generation(self):
        claims = verify_ticket(self.ticket, self.secret, self.scope, **self.handoff)
        self.assertEqual((claims['actor_id'], claims['idempotency_key'], claims['nonce']),
                         (self.actor, self.key, self.nonce))
        retry = issue_ticket(self.secret, self.scope, self.actor, self.key, now=self.now)
        self.assertNotEqual(retry, self.ticket)
        with self.assertRaises(ValueError):
            verify_ticket(retry, self.secret, self.scope, **self.handoff)
        for actor, key in ((str(uuid4()), self.key), (self.actor, str(uuid4()))):
            with self.assertRaises(ValueError):
                inspect_start_ticket(self.ticket, self.scope, actor, key, started_at=self.now)

    def test_root_rejects_invalid_signature_scope_and_handoff_time(self):
        tampered = self.ticket[:-1] + ('0' if self.ticket[-1] != '0' else '1')
        for ticket, secret, scope in ((tampered, self.secret, self.scope),
                                      (self.ticket, bytes(reversed(self.secret)), self.scope),
                                      (self.ticket, self.secret, (str(uuid4()), *self.scope[1:])),
                                      (self.ticket, self.secret, (*self.scope[:2], 'named'))):
            with self.assertRaises(ValueError):
                verify_ticket(ticket, secret, scope, **self.handoff)
        for overrides in (dict(attempt_token=uuid4().hex), dict(confirmed_at=self.now + 151),
                          dict(attempt_started_at=self.now + 31), dict(attempt_started_at=self.now - 6),
                          dict(confirmed_at=self.now - 1), dict(confirmed_at=True)):
            with self.assertRaises(ValueError):
                verify_ticket(self.ticket, self.secret, self.scope, **(self.handoff | overrides))

    def test_key_is_read_only_and_only_panel_group_can_load_mounted_file(self):
        with tempfile.TemporaryDirectory() as name:
            key = Path(name) / 'owner-ticket.key'
            key.write_bytes(self.secret)
            good = dict(st_mode=stat.S_IFREG | 0o440, st_uid=0, st_gid=725, st_nlink=1, st_size=32)
            with (
                patch('backend.whatsapp_pairing_ticket._key_metadata', return_value=key),
                patch('backend.whatsapp_pairing_ticket.os.fstat', return_value=SimpleNamespace(**good)) as meta,
                patch('backend.whatsapp_pairing_ticket.protect_process_from_same_uid') as protect,
                patch('backend.whatsapp_pairing_ticket.os.getgroups', return_value=[725]) as groups,
            ):
                self.assertEqual(load_panel_secret(key), self.secret)
                protect.assert_called_once_with()
                groups.return_value = [987]
                with self.assertRaises(ValueError):
                    load_panel_secret(key)
                self.assertEqual(load_host_secret(key), self.secret)
                for modifications in (dict(st_gid=987), dict(st_uid=os.geteuid() or 999),
                                      dict(st_nlink=2), dict(st_mode=stat.S_IFREG | 0o644)):
                    meta.return_value = SimpleNamespace(**(good | modifications))
                    with self.assertRaises(ValueError):
                        load_host_secret(key)
                meta.return_value = SimpleNamespace(**good)
                path = key.with_name('alias')
                path.symlink_to(key)
                with patch('backend.whatsapp_pairing_ticket._key_metadata', return_value=path):
                    with self.assertRaises(OSError):
                        load_host_secret(path)
