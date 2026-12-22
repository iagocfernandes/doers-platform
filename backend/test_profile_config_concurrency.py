"""Real Doers writers, synthetic Hermes modules and local atomic replacements."""
import contextlib
import fcntl
import multiprocessing
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import yaml

from backend import provider_native_worker as worker
from backend.agent_profiles import NativeAgentProfiles
from backend.broker import ControlBroker
from backend.operations import BrokerError
from backend.test_agent_admin import skill, key
from backend.test_platform import ORG_A, AGENT_A, USER_A
from backend.whatsapp_native_config import write_whatsapp_config


def write(root, action, profile, reached, resume=None, revoked=None):
    home = root if profile == 'default' else root / 'profiles' / profile
    path = home / 'config.yaml'
    flock = fcntl.flock

    def observe(fd, flags):
        # Release the first writer only on proven contention or completed second write.
        if resume is None and flags & fcntl.LOCK_EX:
            try:
                return flock(fd, flags | fcntl.LOCK_NB)
            except BlockingIOError:
                reached.set()
                if flags & fcntl.LOCK_NB:
                    raise
        return flock(fd, flags)

    def replace(target, cfg):
        assert target == path
        tmp = path.with_name(str(os.getpid()) + '.tmp')
        tmp.write_text(yaml.safe_dump(cfg))
        if resume is not None:
            reached.set()
            assert resume.wait(15)
        os.replace(tmp, path)

    active = root if action == 'skills' else home

    def override(value):
        nonlocal active
        previous, active = active, value
        return previous

    constants = SimpleNamespace(get_process_hermes_home=lambda: root, set_hermes_home_override=override,
                                reset_hermes_home_override=override)
    native = SimpleNamespace(get_config_path=lambda: active / 'config.yaml',
                             read_raw_config_readonly=lambda: yaml.safe_load((active / 'config.yaml').read_text()),
                             atomic_config_replace=replace, save_env_value_secure=None, remove_env_value=None)
    modules = {'hermes_constants': constants, 'hermes_cli.config': native,
               'hermes_cli.profiles': SimpleNamespace(write_profile_meta=lambda *a, **kw: None),
               'utils': SimpleNamespace(atomic_write_text=None)}
    with patch.dict(sys.modules, modules), patch.object(fcntl, 'flock', observe):
        if action == 'model':
            catalog = dict(event='result', provider='openai', model='old', models=[dict(id='new')])
            events = []
            with patch.object(worker, 'model_catalog', return_value=catalog):
                worker.execute(dict(action='model', model='new', operation_id='a' * 32,
                                    revision=worker.revision(home, native.read_raw_config_readonly())), home, None, native, None, events.append,
                               lambda: revoked is None or not revoked.is_set(), office_profile=profile)
            assert events[-1]['event'] == ('ready' if revoked is not None else 'result')
        elif action == 'profile':
            profiles = NativeAgentProfiles(root)
            with patch.object(profiles, 'scope', side_effect=lambda pid: contextlib.nullcontext()):
                profiles.apply(profile, dict(name='A', role='B'), {'role'}, [], notify=False, initialize_behavior=True)
        else:
            binding = dict(organization_id=ORG_A, agent_id=AGENT_A, hermes_home=str(root),
                           office_profiles=[dict(id='alpha', name='A', role='R', department='D')])
            broker = ControlBroker([binding], ':memory:')
            with contextlib.closing(broker.audit):
                row = broker.request('processes', ORG_A, AGENT_A, profile_id=profile)['processes'][0]
                args = dict(profile_id=profile, process_id=row['id'], actor_id=USER_A,
                            change=dict(enabled=False, revision=row['revision'], idempotency_key=key()))
                for replay in (False, True):
                    result = broker.request('process_activation', ORG_A, AGENT_A, **args)
                    assert result['command']['replayed'] is replay
        reached.set()


class ConcurrentConfigTests(unittest.TestCase):
    def setUp(self):
        self.ctx = multiprocessing.get_context('spawn')
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.alpha = self.root / 'profiles' / 'alpha'
        for home in (self.alpha, self.root):
            skill(home, 'report', 'report')
            (home / 'config.yaml').write_text('model: {provider: openai, default: old}\nskills: {}\nkeep: 42\n')

    def start(self, action, profile='alpha', resume=None, revoked=None):
        reached = self.ctx.Event()
        process = self.ctx.Process(target=write, args=(self.root, action, profile, reached, resume, revoked))
        process.start()
        self.addCleanup(lambda: process.kill() if process.is_alive() else None)
        self.assertTrue(reached.wait(10), action)
        return process

    def finish(self, process):
        process.join(10)
        self.assertEqual(process.exitcode, 0)

    def race(self, first, second, revoked=None):
        resume = self.ctx.Event()
        one = self.start(first, resume=resume)
        try:
            two = self.start(second, revoked=revoked)
            if revoked is not None:
                revoked.set()
        finally:
            resume.set()
        self.finish(one)
        self.finish(two)
        cfg = yaml.safe_load((self.alpha / 'config.yaml').read_text())
        self.assertEqual(cfg['keep'], 42)
        self.assertEqual(cfg['model']['default'], 'old' if revoked is not None else 'new')
        if 'skills' in (first, second):
            self.assertEqual(cfg['skills'].get('disabled'), ['report'])
        if 'profile' in (first, second):
            self.assertEqual(cfg['display']['language'], 'pt')
        self.assertEqual(yaml.safe_load((self.root / 'config.yaml').read_text())['model']['default'], 'old')

    def test_skills_then_model(self):
        self.race('skills', 'model')

    def test_model_then_skills(self):
        self.race('model', 'skills')

    def test_profile_then_model(self):
        self.race('profile', 'model')

    def test_model_then_profile(self):
        self.race('model', 'profile')

    def test_failed_replace_releases_lock_and_stale_policy_cannot_undo_retry(self):
        path = self.alpha / 'config.yaml'
        before = path.read_bytes()
        with patch.object(os, 'replace', side_effect=OSError('fixture')):
            with self.assertRaisesRegex(OSError, 'fixture'):
                write(self.root, 'model', 'alpha', self.ctx.Event())
        self.assertEqual(path.read_bytes(), before)
        self.finish(self.start('model'))
        after = path.read_bytes()
        self.assertEqual(yaml.safe_load(after)['model']['default'], 'new')
        with self.assertRaises(BrokerError) as conflict:
            write_whatsapp_config(path, before, before, os.getuid(), '.policy-')
        self.assertEqual(conflict.exception.code, 'policy_revision_conflict')
        self.assertEqual(path.read_bytes(), after)

    def test_lock_still_held_after_replacement(self):
        from backend.profile_config_lock import profile_config_lock
        path = self.alpha / 'config.yaml'
        with profile_config_lock(self.alpha):
            tmp = self.alpha / 'replacement'
            tmp.write_bytes(path.read_bytes())
            os.replace(tmp, path)
            with patch('backend.profile_config_lock.time.monotonic', side_effect=[0, 10]):
                with self.assertRaises(TimeoutError):
                    with profile_config_lock(self.alpha):
                        self.fail('lock split after rename')

    def test_worker_refuses_root_path_for_named_profile_before_native_edit(self):
        native = SimpleNamespace(get_config_path=lambda: self.root / 'config.yaml')
        catalog = dict(provider='openai', models=[dict(id='new')])
        with patch.object(worker, 'model_catalog', return_value=catalog):
            with self.assertRaises(worker.WorkerError) as caught:
                worker.execute(dict(action='model', model='new'), self.alpha, None, native, None,
                               lambda event: None, lambda: True, office_profile='alpha')
        self.assertEqual(caught.exception.code, 'provider_binding_not_isolated')

    def test_revocation_during_wait(self):
        self.race('skills', 'model', self.ctx.Event())

    def test_root_can_finish_while_named_profile_waits(self):
        resume = self.ctx.Event()
        one = self.start('skills', resume=resume)
        try:
            self.finish(self.start('model', 'default'))
        finally:
            resume.set()
        self.finish(one)
        self.assertEqual(yaml.safe_load((self.root / 'config.yaml').read_text())['model']['default'], 'new')
        self.assertEqual(yaml.safe_load((self.alpha / 'config.yaml').read_text())['model']['default'], 'old')
