"""A service that is asked to stop: it answers what it was doing, closes its address and leaves soon."""
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest

from backend.operations import OperationClient

SERVICE = '''
import os, sys, time
from backend.broker import serve
class Slow:
    free_operations = frozenset(('connected_action',)) if sys.argv[2] == 'free' else None
    def request(self, operation, organization_id, agent_id):
        time.sleep(float(organization_id))
        return {'done': operation}
serve(Slow(), sys.argv[1], os.getuid(), container=True)
print('closed')
'''


class ServiceStopTests(unittest.TestCase):
    def start(self, kind):
        directory = TemporaryDirectory(prefix='stop-', dir='/tmp')
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / 's.sock'
        process = subprocess.Popen([sys.executable, '-c', SERVICE, str(path), kind], stdout=subprocess.PIPE, text=True, cwd=Path(__file__).parents[1])
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        end = time.monotonic() + 20
        while time.monotonic() < end:
            try:
                OperationClient(path).request('ready', '0', 'x')
                return process, path
            except Exception:  # noqa: BLE001 - not open yet
                time.sleep(.05)
        self.fail('o serviço não abriu')

    def test_a_request_in_progress_is_answered_and_the_address_goes_away(self):
        for kind in ('free', 'one'):
            with self.subTest(kind):
                process, path = self.start(kind)
                answers = []
                asking = threading.Thread(target=lambda: answers.append(OperationClient(path).request('connected_action', '1', 'x')))
                asking.start()
                time.sleep(.3)
                started = time.monotonic()
                process.send_signal(signal.SIGTERM)
                self.assertEqual(process.wait(8), 0)
                self.assertLess(time.monotonic() - started, 4)
                asking.join(5)
                self.assertEqual(answers, [{'done': 'connected_action'}])
                self.assertFalse(path.exists())
                self.assertEqual(process.stdout.read(), 'closed\n')

    def test_nobody_gets_in_while_the_last_answer_is_on_its_way(self):
        process, path = self.start('free')
        answers = []
        asking = threading.Thread(target=lambda: answers.append(OperationClient(path).request('connected_action', '2.5', 'x')))
        asking.start()
        time.sleep(.3)
        process.send_signal(signal.SIGTERM)
        time.sleep(1.2)
        self.assertIsNone(process.poll())
        self.assertFalse(path.exists())
        self.assertEqual(process.wait(8), 0)
        asking.join(5)
        self.assertEqual(answers, [{'done': 'connected_action'}])

    @unittest.skipUnless(hasattr(socket, 'SO_PEERCRED'), 'Linux kernel peer credentials required')
    def test_the_service_with_two_addresses_closes_both(self):
        with TemporaryDirectory(prefix='stop-', dir='/tmp') as directory:
            general, relay = (Path(directory) / name for name in ('broker.sock', 'relay.sock'))
            code = ('import os, sys; from pathlib import Path; from unittest.mock import Mock; from backend.whatsapp_integration_ingress import serve_guided; '
                    'serve_guided(Mock(), Path(sys.argv[1]), os.getuid(), (Path(sys.argv[2]), os.getuid() + 1), lambda *_: True)')
            process = subprocess.Popen([sys.executable, '-c', code, str(general), str(relay)], cwd=Path(__file__).parents[1])
            self.addCleanup(process.wait)
            self.addCleanup(process.kill)
            end = time.monotonic() + 20
            while not (general.exists() and relay.exists()) and time.monotonic() < end:
                time.sleep(.05)
            time.sleep(.5)
            process.send_signal(signal.SIGTERM)
            self.assertEqual(process.wait(8), 0)
            self.assertFalse(general.exists() or relay.exists())

    def test_an_open_connection_that_asks_nothing_does_not_hold_the_service(self):
        process, path = self.start('free')
        with socket.socket(socket.AF_UNIX) as idle:
            idle.connect(str(path))
            time.sleep(.2)
            started = time.monotonic()
            os.kill(process.pid, signal.SIGTERM)
            self.assertEqual(process.wait(8), 0)
            self.assertLess(time.monotonic() - started, 3)


if __name__ == '__main__':
    unittest.main()
