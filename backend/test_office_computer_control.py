"""Lease exclusivity, bounded input, native authority and crash recovery for the pilot."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

from backend.office_computer_control import ComputerControl, NativeDesktop, event_bytes, validate_control
from backend.operations import BrokerError


def request_id():
    return {'request_id': str(uuid4())}


class ControlTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.native = Mock()
        self.native.take.return_value = (4, (123, 640, 480))
        self.control = self.new_control()
        self.addCleanup(self.control.close)

    def new_control(self):
        return ComputerControl(self.root, self.root, lambda _: self.native)

    def take(self):
        result = self.control.request('one', 'acquire', request_id())
        return {'control_id': result['control_id']}

    def test_racing_windows_have_one_winner_even_for_same_actor(self):
        def claim(_):
            try:
                return self.take()
            except BrokerError as e:
                return e.code
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(claim, range(4)))
        self.assertEqual(results.count('computer_control_busy'), 3)
        handle = next(r for r in results if isinstance(r, dict))
        for actor, body in [('two', handle), ('one', {'control_id': 'a' * 43})]:
            with self.assertRaises(BrokerError):
                self.control.request(actor, 'release', body)
        self.native.release.assert_not_called()
        self.native.take.assert_called_once()

    def test_expiry_is_autonomous_and_late_events_cannot_extend_it(self):
        released = threading.Event()
        self.native.release.side_effect = lambda *_: released.set()
        with patch('backend.office_computer_control.IDLE_SECONDS', .05):
            handle = self.take()
            self.assertTrue(released.wait(2))
        with self.assertRaises(BrokerError):
            self.control.request('one', 'heartbeat', handle)
        self.native.use.assert_not_called()

    def test_worker_error_consumes_event_and_releases_lease(self):
        handle = self.take()
        self.native.use.side_effect = OSError()
        click = dict(seq=1, event={'type':'click', 'x':5000, 'y':6000, 'button':'left'}, **handle)
        with self.assertRaises(BrokerError):
            self.control.request('one', 'input', click)
        with self.assertRaises(BrokerError):
            self.control.request('one', 'input', click)
        self.native.use.assert_called_once()
        self.native.release.assert_called_once()
        self.assertNotIn(handle['control_id'].encode(), self.control.path.read_bytes())

    def test_failing_release_is_retried_by_watchdog_and_blocks_inputs(self):
        handle = self.take()
        self.native.release.side_effect = [OSError(), None]
        with self.assertRaises(BrokerError):
            self.control.request('one', 'release', handle)
        with self.assertRaises(BrokerError):
            self.control.request('one', 'heartbeat', handle)
        self.native.use.assert_not_called()
        self.assertEqual(self.native.release.call_count, 2)

    def test_second_broker_cannot_recover_a_live_grant(self):
        handle = self.take()
        other = self.new_control()
        self.addCleanup(other.close)
        with self.assertRaises(BrokerError) as busy:
            other.request('two', 'acquire', request_id())
        self.assertEqual(busy.exception.code, 'computer_control_busy')
        self.assertEqual(self.control.request('one', 'heartbeat', handle)['expires_in'], 30)
        self.native.release.assert_not_called()

    def test_new_broker_recovers_only_the_recorded_native_holder_and_epoch(self):
        handle = self.take()
        viewer = self.native.take.call_args.args[0]
        # Process exit closes the kernel flock descriptor but cannot call lease.release().
        self.control.timer.cancel()
        os.close(self.control.guard)
        self.control.guard = None
        done = threading.Event()
        self.native.release.side_effect = lambda *_: done.set()
        replacement = self.new_control()
        self.addCleanup(replacement.close)
        self.assertTrue(done.wait(2))
        self.assertIsNone(replacement.session)
        self.native.release.assert_called_once_with(viewer, 4)
        with self.assertRaises(BrokerError):
            replacement.request('one', 'heartbeat', handle)
        self.control.session = None

    def test_native_input_checks_holder_epoch_display_and_deadline_under_lock(self):
        # Exercise the actual native dispatch while replacing only the Unix socket and Hermes disk API.
        driver = object.__new__(NativeDesktop)
        driver.home = self.root
        driver.lease = MagicMock(HUMAN='human')
        driver._safe_lease = Mock()
        stream = MagicMock()
        display = (100, 1440, 900)
        driver.connect = Mock(return_value=(stream, display))
        held = driver.lease.get.return_value
        held.holder, held.viewer_id, held.epoch = 'human', 'viewer', 19
        event = {'type': 'click', 'button':'left', 'x':10000, 'y':0}
        now = time.monotonic()
        for identity, epoch, screen, deadline in [('stale', 19, display, now+5), ('viewer', 20, display, now+5),
                                                  ('viewer', 19, (101, 1440, 900), now+5), ('viewer', 19, display, now)]:
            with self.assertRaises(BrokerError):
                driver.use(identity, epoch, screen, deadline, event)
        stream.sendall.assert_not_called()
        held.holder = 'agent'
        with self.assertRaises(BrokerError):
            driver.use('viewer', 19, display, now+5, event)
        held.holder = 'human'
        driver.use('viewer', 19, display, now+5, event)
        stream.sendall.assert_called_once_with(b''.join(struct.pack('>BBHH', 5, mask, 1439, 0) for mask in (0,1,0)))

    def test_rfb_accepts_single_key_chord_click_and_scroll_only(self):
        good = {'type':'key', 'key':'ç', 'modifiers':['Control']}
        self.assertEqual(event_bytes(good, 960, 600), b''.join(struct.pack('>BBHI', 4, down, 0, sym) for down,sym in
                                                                [(1,0xffe3),(1,231),(0,231),(0,0xffe3)]))
        scroll = {'type':'scroll','x':0,'y':10000,'direction':'down'}
        self.assertEqual(event_bytes(scroll, 1440, 900), b''.join(struct.pack('>BBHH',5,m,0,899) for m in (0,16,0)))
        for event in [good | {'key':'text input'}, good | {'key':'\n'}, good | {'modifiers':['Mouse']},
                      good | {'clipboard':'secret'}, scroll | {'x':True}, scroll | {'y':10001}, [], {'type':'shell'}]:
            with self.subTest(event=event), self.assertRaises(BrokerError):
                validate_control('input', dict(control_id='a'*43, seq=1, event=event))

    def test_rfb_batch_preserves_order_and_checks_every_event_before_input(self):
        first = {'type':'key', 'key':'a', 'modifiers':[]}
        second = {'type':'key', 'key':'Enter', 'modifiers':[]}
        batch = {'type':'batch', 'events':[first, second]}
        self.assertEqual(event_bytes(batch, 1440, 900),
                         event_bytes(first, 1440, 900) + event_bytes(second, 1440, 900))
        for events in ([], [first] * 33, [first, {'type':'shell'}], [batch]):
            with self.assertRaises(BrokerError):
                validate_control('input', dict(control_id='a'*43, seq=1, event=batch | {'events':events}))
