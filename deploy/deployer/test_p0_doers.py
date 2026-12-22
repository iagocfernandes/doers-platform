from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import deployer
import p0_doers
from backend.agent_profiles import AgentProfiles, digest
from p0_doers import AGENT, DROPIN, GUARD, GATEWAY, OLD_TOOLS, ORG, P0, SERVICES, Rejected

COMMIT = 'a' * 40
IMAGE = 'ghcr.io/example/doers@sha256:' + 'b' * 64
HOST = 'p0.example.test'
SEEDS = [dict(id='default', name='Steve', role='Direção'), dict(id='snoop', name='Snoop', role='Vendas')]


class Native:
    def observe(self, pid):
        return dict(soul='', native_revision='1', integrations=[])

    def catalog(self, ids):
        return []


class Host:
    """systemd e Docker falsos: o que cada processo enxerga depende dos drop-ins carregados."""

    def __init__(self, root):
        self.root, self.calls, self.pid = root, [], 100
        self.pids = {unit: str(index) for index, unit in enumerate((*SERVICES, GATEWAY, 'doers-gustavo.service'), 10)}
        self.active, self.panel, self.loaded = set(self.pids), False, set()
        self.compatible, self.on_stop, self.reload_needed, self.time = True, None, set(), 0
        self.idle, self.restarts, self.looping = set(), 0, False
        # Diretório do provedor, montado no painel atual: some se o serviço parar sem proteção.
        self.preserve, self.orphaned, self.fail = False, False, None

    def run(self, args, *, timeout=120, output=None):
        self.calls.append(args)
        if self.fail and self.fail(args):
            raise OSError('falha injetada')
        return (self.answer(args) + '\n').encode()

    def answer(self, args):
        if args[:2] == ['systemctl', 'show']:
            unit = args[-1]
            self.restarts += self.looping
            return {'NRestarts': str(self.restarts), 'MainPID': self.pids.get(unit, '0'), 'ActiveState': 'active' if unit in self.active else 'inactive',
                    'NeedDaemonReload': 'yes' if unit in self.reload_needed else 'no'}[args[2].split('=')[1]]
        if args[:2] == ['systemctl', 'list-units']:
            return '\n'.join(f'{unit} loaded active running x' for unit in sorted(self.active | (self.idle if '--all' in args else set())))
        if args == ['systemctl', 'daemon-reload']:
            self.loaded = {unit for unit in SERVICES if self.dropin(unit).exists()}
            self.preserve = any('RuntimeDirectoryPreserve=yes' in path.read_text()
                                for path in self.dropin(SERVICES[2]).parent.glob('*.conf'))
        elif args[1] == 'stop':
            self.active.discard(args[-1])
            self.orphaned |= args[-1] == SERVICES[2] and not self.preserve
            if self.on_stop and args[-1] == SERVICES[-1]:
                self.on_stop()
        elif args[1] == 'start':
            socket = self.root / 'run/doers-provider-office/provider.sock'
            if args[-1] == SERVICES[2]:
                if socket.exists():
                    raise OSError('o provedor não inicia com o socket anterior')
                socket.touch()
            self.pid += 1
            self.pids[args[-1]] = str(self.pid)
            self.active.add(args[-1])
            old = self.root / 'srv/doers/platform/releases/velha'
            source = self.root / 'srv/doers/platform/releases' / (COMMIT if args[-1] in self.loaded else 'velha')
            view = self.root / 'proc' / str(self.pid) / 'root' / str(old / 'backend').lstrip('/')
            view.mkdir(parents=True)
            (view / 'service_protocol.py').write_bytes((source / 'backend/service_protocol.py').read_bytes())
        elif args[:2] == ['docker', 'ps']:
            return 'doers-platform velho' + ('\ndoers-platform-p0 novo' if self.panel else '')
        elif args[:3] == ['docker', 'image', 'inspect']:
            return COMMIT
        elif args[:2] == ['docker', 'inspect']:
            return '2026-11-28T00:00:00Z'
        elif args[:2] == ['docker', 'compose']:
            self.panel = 'up' in args
        return ''

    def dropin(self, unit):
        return self.root / 'etc/systemd/system' / (unit + '.d') / DROPIN

    def get_json(self, url, host_header, *, timeout):
        return 200, ({'control_protocol': {'compatible': self.compatible}} if HOST in url else {'service': 'doers-panel'})

    def monotonic(self):
        return self.time

    def sleep(self, seconds):
        self.time += seconds


class P0Tests(unittest.TestCase):
    def setUp(self):
        connect = patch.object(p0_doers, 'connect')
        connect.start()
        self.addCleanup(connect.stop)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.platform = self.root / 'srv/doers/platform'
        for name in ('config', 'control', 'office', 'p0', 'releases/velha/backend',
                     f'releases/{COMMIT}/backend'):
            (self.platform / name).mkdir(parents=True)
        for name in ('etc/systemd/system', 'run/doers-office', 'run/doers-provider-office', 'proc/13', 'home'):
            (self.root / name).mkdir(parents=True)
        (self.platform / 'app').symlink_to(self.platform / 'releases/velha')
        (self.platform / 'releases/velha/backend/service_protocol.py').write_bytes(b'')
        source = b'CONTROL_PROTOCOL = 1\n'
        (self.platform / 'releases' / COMMIT / 'backend/service_protocol.py').write_bytes(source)
        (self.root / 'run/doers-provider-office/provider.sock').touch()
        (self.root / 'proc/13/environ').write_bytes(b'A=1\0DOERS_OFFICE_TOOLS_SOCKET=' + OLD_TOOLS.encode() + b'\0')
        self.write('p0/release.json', dict(
            format='doers-release-v1', commit=COMMIT, created_at='2026-12-22T00:00:00Z', control_protocol=1,
            panel_image=IMAGE, files={'backend/service_protocol.py': hashlib.sha256(source).hexdigest()}))
        ids = dict(organization_id=ORG, agent_id=AGENT)
        self.entry = dict(ids, broker_socket='/run/doers-control/broker.sock',
                          office_socket='/run/doers-office/broker.sock',
                          provider_socket='/run/doers-provider-office/provider.sock',
                          integration_configuration_socket=f'/run/doers-integration-settings/{ORG}/broker.sock')
        self.pilot = dict(organization_id=ORG, agent_id='piloto', broker_socket='/run/doers-assistant-pilot/control/broker.sock')
        self.other = dict(organization_id='outra', agent_id='outro', broker_socket='/run/doers-outro/broker.sock')
        self.write('config/agent-bindings.json', [self.other, self.entry, self.pilot])
        self.write('config/control-bindings.json', [dict(ids, hermes_home=str(self.root / 'home'))])
        self.write('config/office-actions.json', dict(bindings=[dict(ids)], api_keys={'default': 'CHAVE_PRIVADA'}))
        self.write('config/provider-office-bindings.json', [dict(ids, hermes_home='/x', allow_provider_changes=True)])
        self.office = self.platform / 'office/actions.sqlite'
        with closing(sqlite3.connect(self.office)) as db:
            db.executescript('CREATE TABLE office_runs(status TEXT); CREATE TABLE office_work_executions(state TEXT);')
        self.profiles = self.platform / f'control/profiles-{AGENT}.sqlite'
        self.registry(None).db.close()
        self.host = Host(self.root)
        self.p0 = P0(COMMIT, HOST, self.host, self.root)
        for target, value in ((deployer, 'ROOT_UID'), (p0_doers.os, 'chown')):
            patcher = patch.object(target, value, os.getuid() if value == 'ROOT_UID' else lambda *args: None)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write(self, name, data):
        (self.platform / name).write_text(json.dumps(data))

    def registry(self, binding):
        """binding=None abre com o escopo antigo; (ORG, AGENT), como a main."""
        return AgentProfiles(self.root / 'home', self.profiles, SEEDS, native=Native(), binding=binding)

    def enqueue(self):
        with closing(sqlite3.connect(self.office)) as db:
            db.execute("INSERT INTO office_runs VALUES('running')")
            db.commit()

    def assert_stops(self, message, call):
        with self.assertRaises(Rejected) as caught:
            call()
        self.assertIn(message, str(caught.exception))

    def changed(self):
        return [args for args in self.host.calls if args[:2] == ['docker', 'compose'] or
                args[0] == 'systemctl' and args[1] in ('stop', 'start', 'restart', 'daemon-reload')]

    def test_digest_matches_the_backend(self):
        self.assertEqual(p0_doers.digest(['/srv/é', ORG]), digest(['/srv/é', ORG]))

    def test_check_and_simulation_do_not_change_the_host(self):
        def tree():
            return {str(path): None if path.name.endswith('-shm') else path.read_bytes()
                    for path in self.root.rglob('*') if path.is_file()}
        # No host o controle mantém o banco aberto, e os auxiliares do SQLite já existem.
        live = self.registry(None).db
        self.addCleanup(live.close)
        before = tree()
        output = io.StringIO()
        with (patch.object(p0_doers.os, 'geteuid', return_value=0), patch.object(p0_doers, 'P0', return_value=self.p0),
              redirect_stdout(output)):
            for action in ('conferir', 'aplicar'):
                self.assertEqual(p0_doers.main([action, '--commit', COMMIT, '--host', HOST]), 0)
        self.assertIn('SIMULAÇÃO', output.getvalue())
        self.assertNotIn('CHAVE_PRIVADA', output.getvalue())
        self.assertEqual(self.changed(), [])
        self.assertEqual(tree(), before)

    def test_apply_and_revert_restore_the_previous_set(self):
        custom = json.dumps(dict(name='Snoop editado', visible=True))
        with closing(sqlite3.connect(self.profiles)) as db:
            db.execute("UPDATE agent_profile_records SET metadata=? WHERE id='snoop'", (custom,))
            db.commit()
        self.p0.apply()
        self.assertTrue(self.host.panel)
        self.assertEqual(os.readlink(self.root / OLD_TOOLS.lstrip('/')), p0_doers.NEW_TOOLS)
        self.assertEqual(json.loads((self.platform / 'p0/agent-bindings.json').read_text()), [
            dict(self.entry, provider_subscription_only=False)])
        provider = json.loads((self.platform / 'p0/provider-office-bindings.json').read_text())
        self.assertIs(provider[0]['provider_subscription_only'], False)
        compose = (self.platform / 'p0/compose.json').read_text()
        self.assertNotIn('doers-outro', compose)
        environment = json.loads(compose)['services']['panel']['environment']
        self.assertEqual({environment['DOERS_ASSISTANT_PUBLIC_ORIGIN'], environment['DOERS_ASSISTANT_DB']}, {''})
        self.assertNotIn(GATEWAY, {args[-1] for args in self.changed()})
        # O controle novo inicia e passa os registros para o escopo novo.
        self.registry((ORG, AGENT)).db.close()
        self.assertEqual(self.p0.revert(), 2)
        self.assertFalse(self.host.panel)
        self.assertFalse((self.root / OLD_TOOLS.lstrip('/')).is_symlink())
        self.assertFalse(any(self.host.dropin(unit).exists() for unit in SERVICES))
        self.assertEqual((self.platform / 'app').resolve().name, 'velha')
        with closing(sqlite3.connect(self.profiles)) as db:
            row = db.execute("SELECT metadata FROM agent_profile_records WHERE scope=? AND id='snoop'",
                             (digest(str(self.root / 'home')),)).fetchone()
        self.assertEqual(row[0], custom)
        self.p0.apply()  # A volta deixa o host pronto para outra tentativa.

    def test_work_admitted_before_the_stop_cancels_the_swap(self):
        self.host.on_stop = self.enqueue
        self.assert_stops('entrou trabalho', self.p0.apply)
        self.assertEqual(self.host.active, set(self.host.pids))
        self.assertEqual(self.host.loaded, set())
        self.assertFalse(self.host.panel or self.p0.snapshot.exists())

    def test_unhealthy_release_can_be_reverted(self):
        self.host.compatible = False
        self.assert_stops('sem saúde', self.p0.apply)
        self.p0.revert()
        self.assertFalse(self.host.panel)

    def test_revert_never_removes_the_directory_mounted_in_the_current_panel(self):
        def clean():
            self.assertFalse(self.host.orphaned)
            self.assertFalse(any((self.host.dropin(unit).with_name(name)).exists()
                                 for unit in SERVICES for name in (DROPIN, GUARD)))
        with self.subTest('gravação falha depois do registro'):
            write = p0_doers.atomic_write

            def broken(path, *args):
                if path.name == 'compose.json':
                    raise OSError
                write(path, *args)
            with patch.object(p0_doers, 'atomic_write', broken), self.assertRaises(OSError):
                self.p0.apply()
            self.p0.revert()
            clean()
        with self.subTest('daemon-reload falha'):
            self.host.fail = lambda args: args[1] == 'daemon-reload'
            self.assert_stops('daemon-reload', self.p0.apply)
            self.host.fail = None
            self.p0.revert()
            clean()
        with self.subTest('volta repetida depois da checagem de saúde'):
            self.p0.apply()
            with patch.object(self.p0, 'healthy', side_effect=Rejected('sem saúde')):
                self.assert_stops('sem saúde', self.p0.revert)
            self.p0.revert()
            clean()

    def test_interrupted_revert_can_be_repeated(self):
        self.p0.apply()
        self.registry((ORG, AGENT)).db.close()
        with patch.object(self.p0, 'remove_dropins', side_effect=Rejected('interrompido')):
            self.assert_stops('interrompido', self.p0.revert)
        # O host reinicia aqui: com os drop-ins ainda presentes, sobe o controle novo.
        self.registry((ORG, AGENT)).db.close()
        self.assertEqual(self.p0.revert(), 2)

    def test_crash_loop_is_not_accepted_as_live(self):
        self.host.looping = True
        self.assert_stops('reiniciando', self.p0.apply)
        self.host.looping = False
        self.p0.revert()
        with patch.object(p0_doers, 'connect', side_effect=ConnectionRefusedError):
            self.assert_stops('sem resposta', self.p0.apply)

    def test_new_code_must_be_visible_to_each_process(self):
        with patch.object(self.host, 'dropin', return_value=self.root / 'nao-carregado'):
            self.assert_stops('não enxerga', self.p0.apply)

    def test_neighbor_restart_is_reported(self):
        def restart_neighbor():
            self.host.pids['doers-gustavo.service'] = '999'
        self.host.on_stop = restart_neighbor
        self.assert_stops('doers-gustavo.service', self.p0.apply)

    def test_neighbor_already_in_a_restart_loop_is_ignored(self):
        self.host.pids['doers-provider-joao.service'] = '50'
        self.host.active.add('doers-provider-joao.service')
        sleep = self.host.sleep

        def restarting(seconds):
            sleep(seconds)
            self.host.pids['doers-provider-joao.service'] = str(int(self.host.time) + 1000)
        with patch.object(self.host, 'sleep', restarting):
            self.p0.apply()
            self.p0.revert()

        def unstable(seconds):
            sleep(seconds)
            self.host.pids['doers-gustavo.service'] = str(int(self.host.time) + 2000)
        calls = len(self.changed())
        with patch.object(self.host, 'sleep', unstable):
            self.assert_stops('doers-gustavo.service', self.p0.apply)
        self.assertEqual(len(self.changed()), calls)
        self.p0.apply()
        with patch.object(self.host, 'sleep', unstable):
            self.assert_stops('doers-gustavo.service', self.p0.revert)
        self.assertFalse(self.host.panel or any(self.host.dropin(unit).exists() for unit in SERVICES))
        self.assertEqual(self.host.active & set(SERVICES), set(SERVICES))

    def test_check_blocks_before_any_change(self):
        def imported(db):
            db.execute("UPDATE agent_profile_records SET metadata=? WHERE id='snoop'", (json.dumps(
                {'integrations': [{'source_profile_id': 'default', 'server_name': 'x'}]}),))

        def pending(db):
            db.execute("INSERT INTO agent_profile_commands VALUES('s','k','d','a','patch','snoop','pending',0)")
        for change in (imported, pending):
            with self.subTest(change.__name__):
                original = self.profiles.read_bytes()
                with closing(sqlite3.connect(self.profiles)) as db:
                    change(db)
                    db.commit()
                self.assert_stops('conexões importadas', self.p0.apply)
                self.profiles.write_bytes(original)
        self.host.idle = {'doers-provider-joao.service'}
        for unit in ('doers-gustavo.service', 'doers-provider-joao.service'):
            self.host.reload_needed = {unit}
            self.assert_stops('ainda não carregada', self.p0.apply)
        self.host.reload_needed = set()
        self.write('config/control-bindings.json', [self.other])
        self.assert_stops('não é exclusivo', self.p0.apply)
        self.assertEqual(self.changed(), [])

    def test_busy_office_and_unknown_state_block(self):
        self.enqueue()
        self.assert_stops('ocupado', self.p0.apply)
        self.registry((ORG, AGENT)).db.close()
        self.assert_stops('estado desconhecido', self.p0.apply)
        self.assertEqual(self.changed(), [])

    def test_requires_root(self):
        with patch.object(p0_doers.os, 'geteuid', return_value=1000), redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(p0_doers.main(['aplicar', '--commit', COMMIT, '--host', HOST, '--executar']), 1)
        self.assertIn('sudo', errors.getvalue())


if __name__ == '__main__':
    unittest.main()
