import importlib.util,json,os,tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock,call,patch
from tenant_profile import load_profile

spec=importlib.util.spec_from_file_location('reload_ops',Path(__file__).with_name('config_reload.py'))
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
r.use_profile(load_profile('gustavo'))

class NativeBridgeIdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.native=self.root/'native';self.copy=self.root/'copy'
        for folder in (self.native,self.copy):
            folder.mkdir();(folder/'bridge.js').write_text("import './helper.js';")
            (folder/'helper.js').write_text('trusted source');(folder/'package.json').write_text('{}')
        self.ns={'Path':Path,'os':os};exec(r.BRIDGE_IDENTITY,self.ns)
        self.ns.update(NATIVE_BRIDGE=self.native,COPIED_BRIDGE=self.copy)
        self.args=[b'/opt/tools/node/bin/node',str(self.copy/'bridge.js').encode(),b'--port',b'3000',b'--session',b'/tenant/home/whatsapp/session',b'--mode',b'self-chat']
    def matches(self,args=None,exe='/opt/tools/node/bin/node'):
        return self.ns['own_bridge_command'](self.args if args is None else args,exe)
    def test_identical_copy_and_native_entry_are_recognized(self):
        self.assertTrue(self.matches())
        args=self.args.copy();args[1]=str(self.native/'bridge.js').encode();self.assertTrue(self.matches(args))
    def test_bot_mode_retains_exact_source_session_and_command_guards(self):
        args=self.args.copy();args[7]=b'bot';self.assertTrue(self.matches(args))
        (self.copy/'helper.js').write_text('modified')
        with self.assertRaisesRegex(RuntimeError,'bridge_source_mismatch'):self.matches(args)
    def test_modified_local_import_is_rejected(self):
        (self.copy/'helper.js').write_text('modified')
        with self.assertRaisesRegex(RuntimeError,'bridge_source_mismatch'):self.matches()
    def test_source_symlink_is_rejected(self):
        (self.copy/'helper.js').unlink();(self.copy/'helper.js').symlink_to(self.native/'helper.js')
        with self.assertRaisesRegex(RuntimeError,'bridge_source_symlink'):self.matches()
    def test_other_path_or_executable_is_not_recognized(self):
        args=self.args.copy();args[1]=b'/tenant/home/untrusted/bridge.js';self.assertFalse(self.matches(args))
        self.assertFalse(self.matches(exe='/usr/bin/node'))
    def test_other_session_port_mode_or_extra_argument_is_rejected(self):
        for index,value in ((3,b'3001'),(5,b'/other/session'),(7,b'unknown')):
            args=self.args.copy();args[index]=value;self.assertFalse(self.matches(args))
        self.assertFalse(self.matches(self.args+[b'--extra']))
    def test_missing_or_extra_source_file_is_rejected(self):
        (self.copy/'unexpected.js').write_text('extra')
        with self.assertRaisesRegex(RuntimeError,'bridge_source_mismatch'):self.matches()

    def test_legacy_copy_requires_explicit_drain_exact_approved_hash_and_unchanged_helpers(self):
        import hashlib
        legacy="reviewed old bridge"
        (self.copy/'bridge.js').write_text(legacy)
        self.ns['APPROVED_LEGACY_BRIDGE']=hashlib.sha256(legacy.encode()).hexdigest()
        with self.assertRaisesRegex(RuntimeError,'bridge_source_mismatch'):self.matches()
        self.ns['ALLOW_LEGACY_COPIED_DRAIN']=True
        self.assertTrue(self.matches())
        (self.copy/'helper.js').write_text('unreviewed helper')
        with self.assertRaisesRegex(RuntimeError,'bridge_source_mismatch'):self.matches()
        (self.copy/'helper.js').write_text('trusted source')
        (self.copy/'bridge.js').write_text('unreviewed bridge')
        with self.assertRaisesRegex(RuntimeError,'bridge_source_mismatch'):self.matches()
        (self.copy/'bridge.js').write_text(legacy)
        self.ns['ALLOW_LEGACY_COPIED_DRAIN']=False
        with self.assertRaisesRegex(RuntimeError,'bridge_source_mismatch'):self.matches()

class ReloadTests(unittest.TestCase):
    def test_scheduled_cron_opt_in_is_checked_and_saved_by_launch(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);socket_root=root/'sockets';socket_root.mkdir()
            updater=Mock();updater.inspect.return_value={'Id':'old','Image':'old-id','Config':{'Image':'old-tag'}}
            with patch.object(r,'ROOT',root),patch.object(r.b,'SOCKET_ROOT',socket_root), \
                    patch.object(r,'operator_script',return_value=Path('/ops/config_reload.py')), \
                    patch.object(r,'load_updater',return_value=updater),patch.object(r.b,'idle_work') as idle, \
                    patch.object(r.b,'bridge_state'),patch.object(r.b,'connected_empty'), \
                    patch.object(r.b,'credentials_metadata'),patch.object(r.b,'policy_snapshot',return_value={}), \
                    patch.object(r.os,'getxattr',return_value=b'',create=True),patch.object(r.b,'save') as save, \
                    patch.object(r.subprocess,'run',return_value=Mock(returncode=0)), \
                    patch.object(r,'load',return_value={'success':True}),patch('builtins.print'):
                r.launch(allow_scheduled_cron_window=True)
            idle.assert_called_once_with(updater,allow_scheduled_cron_window=True)
            self.assertIs(save.call_args.args[1]['allow_scheduled_cron_window'],True)

    def test_worker_rechecks_the_cron_window_and_cleans_up_before_stop(self):
        path=Path('/fixture/journal.json')
        data=dict(self.data(),old_container_id='old',image_id='old-id',policy={},
                  stop_requested=False,allow_scheduled_cron_window=True)
        updater=Mock();updater.inspect.return_value={'Id':'old','Image':'old-id'}
        with patch.object(r,'load',return_value=data),patch.object(r,'load_updater',return_value=updater), \
                patch.object(r.b,'idle_work',side_effect=[None,None,None,r.Error('cron_requires_separate_drain')]) as idle, \
                patch.object(r.b,'bridge_state',return_value={'processes':[{}]}), \
                patch.object(r.b,'connected_empty'),patch.object(r.b,'credentials_metadata'), \
                patch.object(r.b,'policy_snapshot',return_value={}),patch.object(r.b,'validate_process'), \
                patch.object(r.b,'save'),patch.object(r.b,'rules',return_value=[]),patch.object(r.b,'run') as run, \
                patch.object(r.time,'sleep'),patch.object(r,'cleanup') as cleanup:
            with self.assertRaisesRegex(r.Error,'cron_requires_separate_drain'):r.worker(path)
        self.assertEqual(idle.call_args_list,[call(updater,allow_scheduled_cron_window=True)]*4)
        self.assertFalse(data['stop_requested']);run.assert_not_called();cleanup.assert_called_once_with(path)

    def test_worker_rejects_a_nonboolean_cron_window_journal_value(self):
        data=dict(self.data(),allow_scheduled_cron_window='true')
        path=Path('/fixture/journal.json');updater=Mock()
        with patch.object(r,'load',return_value=data),patch.object(r,'load_updater',return_value=updater), \
                patch.object(r,'cleanup') as cleanup:
            with self.assertRaisesRegex(r.Error,'invalid_scheduled_cron_window'):r.worker(path)
        updater.inspect.assert_not_called();cleanup.assert_called_once_with(path)

    def test_legacy_drain_never_persists_into_post_restart_probe(self):
        try:
            r.configure_legacy_drain(True)
            self.assertIn('ALLOW_LEGACY_COPIED_DRAIN=True',r._bridge_probe)
            r.configure_legacy_drain(False)
            self.assertEqual(r._bridge_probe,r._DEFAULT_BRIDGE_PROBE)
            with self.assertRaises(r.Error):r.launch(drain_legacy_copied_bridge=True)
        finally:r.configure_legacy_drain(False)

    def test_requested_mode_must_match_the_single_verified_process(self):
        process={'pid':42,'uid':22001,'ticks':123,'own_command':True,'bridge_mode':'bot'}
        self.assertTrue(r.bridge_mode_matches({'processes':[process]},'bot'))
        self.assertFalse(r.bridge_mode_matches({'processes':[process]},'self-chat'))
        self.assertFalse(r.bridge_mode_matches({'processes':[]},'bot'))
        self.assertFalse(r.bridge_mode_matches({'processes':[process,process]},'bot'))
        with self.assertRaises(r.Error):r.bridge_mode_matches({'processes':[dict(process,uid=999)]},'bot')
    def data(self):return {'label':'doers-gustavo-maint-reload-fixture','stop_requested':True,'acl_armed':True,'success':False,'kind':'same_image_config_reload'}
    def test_known_stopped_service_starts_without_stale_gateway_guard(self):
        with patch.object(r,'service_state',return_value='inactive'),patch.object(r.b,'run') as run:
            u=Mock();self.assertEqual(r.recover_intentional_stop(self.data(),u),'stopped_service_started')
            run.assert_called_once_with(['systemctl','start','doers-gustavo.service'],timeout=45)
            u.gateway_idle.assert_not_called()
    def test_active_busy_starting_or_unknown_service_is_never_restarted(self):
        for state in ('active','activating','unknown',''):
            with patch.object(r,'service_state',return_value=state),patch.object(r.b,'run') as run:
                self.assertEqual(r.recover_intentional_stop(self.data(),Mock()),'active_or_unknown_left_untouched')
                run.assert_not_called()
    def test_unrequested_stop_never_starts_service(self):
        with patch.object(r,'service_state') as state,patch.object(r.b,'run') as run:
            self.assertEqual(r.recover_intentional_stop({'stop_requested':False},Mock()),'not_stopped_by_reload')
            state.assert_not_called();run.assert_not_called()
    def test_release_requires_new_container_and_exact_same_image(self):
        data={'old_container_id':'old','image_id':'sha256:approved','image':'approved-tag'}
        info={'Id':'new','Image':'sha256:approved','Config':{'Image':'approved-tag'},'State':{'Running':True}}
        self.assertTrue(r.same_new_instance(info,data))
        for change in ({'Id':'old'},{'Image':'sha256:other'},{'Config':{'Image':'other-tag'}},{'State':{'Running':False}}):
            self.assertFalse(r.same_new_instance(dict(info,**change),data))
    def test_cleanup_restores_acl_despite_network_and_recovery_errors(self):
        data=self.data()
        with patch.object(r,'load',return_value=data),patch.object(r.b,'remove_network',side_effect=RuntimeError()),patch.object(r.b,'restore_acl') as acl,patch.object(r,'load_updater'),patch.object(r,'recover_intentional_stop',side_effect=RuntimeError()),patch.object(r.b,'save'):
            with self.assertRaises(r.Error):r.cleanup(Path('/fixture/journal.json'))
            acl.assert_called_once_with(data)
    def test_guardian_cleanup_does_not_repeat_recovery(self):
        data=self.data()
        with patch.object(r,'load',return_value=data),patch.object(r.b,'remove_network'),patch.object(r.b,'restore_acl'),patch.object(r,'load_updater'),patch.object(r,'recover_intentional_stop',return_value='stopped_service_started') as recovery,patch.object(r.b,'save'):
            r.cleanup(Path('/fixture/journal.json'));r.cleanup(Path('/fixture/journal.json'))
            recovery.assert_called_once()
    def test_inspection_excludes_environment_secret_values(self):
        with patch.object(r.b,'run',return_value='{"Id":"container"}') as run:
            self.assertEqual(r.inspect_runtime(),{'Id':'container'})
            template=run.call_args.args[0][-1]
            self.assertNotIn('.Config.Env',template)
            self.assertIn('.Config.Image',template)
    def test_setup_probe_returns_only_boolean_and_error_code(self):
        self.assertNotIn('runtime.env',r.SETUP_PROBE)
        self.assertNotIn('DOERS_COMPOSIO_API_KEY',r.SETUP_PROBE)
        self.assertIn("'configured'",r.SETUP_PROBE)
        self.assertIn("assert chunk,'broker_eof'",r.SETUP_PROBE)
        self.assertIn('len(raw)<=1048576',r.SETUP_PROBE)

    def test_guardian_can_recover_a_stop_that_finishes_after_first_cleanup(self):
        data=self.data()
        with patch.object(r,'load',return_value=data),patch.object(r.b,'remove_network'),patch.object(r.b,'restore_acl'),patch.object(r,'load_updater'),patch.object(r,'recover_intentional_stop',side_effect=['active_or_unknown_left_untouched','stopped_service_started']) as recovery,patch.object(r.b,'save'):
            r.cleanup(Path('/fixture/journal.json'));self.assertFalse(data['recovery_checked'])
            r.cleanup(Path('/fixture/journal.json'));self.assertTrue(data['recovery_checked'])
            self.assertEqual(recovery.call_count,2)

    def test_optional_target_requires_new_id_and_approved_target_image(self):
        data={'old_container_id':'old','image_id':'sha256:old','image':'old-tag','target_image_id':'sha256:new','target_image':'new-tag'}
        info={'Id':'new-container','Image':'sha256:new','Config':{'Image':'new-tag'},'State':{'Running':True}}
        self.assertTrue(r.same_new_instance(info,data))
        self.assertFalse(r.same_new_instance(dict(info,Image='sha256:old'),data))
        self.assertFalse(r.same_new_instance(dict(info,Config={'Image':'old-tag'}),data))
    def test_locked_target_id_mismatch_stops_before_image_code_probe(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();commit='a'*40;source=root/'releases'/commit;source.mkdir(parents=True)
            with patch.object(r,'ROOT',root),patch.object(r.b,'run',return_value='sha256:'+'b'*64) as run:
                with self.assertRaises(r.Error):r.verify_target(Mock(),'doers-gustavo-runtime:'+commit[:12]+'-catalog','sha256:'+'c'*64,source,commit)
                self.assertEqual(run.call_count,1)
    def test_target_checks_source_manifest_and_image_file_hashes_offline(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();commit='a'*40;source=root/'releases'/commit;source.mkdir(parents=True)
            (source/'source-manifest.json').write_text(json.dumps({'files':{'backend/example.py':'a'*64}}));u=Mock()
            with patch.object(r,'ROOT',root),patch.object(r.b,'run',side_effect=['sha256:'+'c'*64,'native_whatsapp_contract_verified','approved_source_image_verified']) as run:
                r.verify_target(u,'doers-gustavo-runtime:'+commit[:12]+'-catalog','sha256:'+'c'*64,source,commit)
                u.verify_manifest.assert_called_once_with(source,commit)
                guard=run.call_args_list[1].args[0]
                self.assertEqual(guard[1:], [str(Path(r.__file__).with_name('verify_native_whatsapp.py').absolute()),
                                              '--tenant', r.PROFILE.slug, '--image', 'sha256:'+'c'*64])
                args=run.call_args.args[0];self.assertIn('none',args);self.assertIn('--read-only',args)
                self.assertIn('hashlib.sha256',args[-2]);self.assertNotIn('Config.Env',' '.join(args))
    def test_image_rollback_on_known_stop_does_not_require_gateway_idle(self):
        data=self.data();data.update(image_change_requested=True,compose_change_requested=True,image='old-tag')
        with patch.object(r,'service_state',return_value='inactive'),patch.object(r,'restore_original_image') as restore,patch.object(r.b,'run') as run:
            u=Mock();self.assertEqual(r.recover_after_failure(data,u),'old_image_stopped_service_started')
            restore.assert_called_once_with(data,u);run.assert_called_once_with(['systemctl','start',r.SERVICE],timeout=45)
            u.gateway_idle.assert_not_called()
    def test_active_healthy_target_is_preserved_for_operator_followup(self):
        data=self.data();data.update(image_change_requested=True,compose_change_requested=True,image='old-tag',image_id='sha256:old')
        info={'Image':'sha256:new','State':{'Health':{'Status':'healthy'}}}
        with patch.object(r,'service_state',return_value='active'),patch.object(r,'inspect_runtime',return_value=info),patch.object(r.b,'idle_work'),patch.object(r.b,'bridge_state'),patch.object(r.b,'connected_empty'),patch.object(r.b,'rollback',return_value=True) as rollback:
            self.assertEqual(r.recover_after_failure(data,Mock()),'active_or_unknown_left_untouched')
            rollback.assert_not_called()
    def test_busy_or_unhealthy_target_never_gets_image_rollback(self):
        data=self.data();data.update(image_change_requested=True,compose_change_requested=True,image='old-tag',image_id='sha256:old')
        for health,busy in (('healthy',True),('starting',False)):
            info={'Image':'sha256:new','State':{'Health':{'Status':health}}}
            with patch.object(r,'service_state',return_value='active'),patch.object(r,'inspect_runtime',return_value=info),patch.object(r.b,'idle_work',side_effect=r.Error('busy') if busy else None),patch.object(r.b,'rollback') as rollback:
                self.assertEqual(r.recover_after_failure(data,Mock()),'active_or_unknown_left_untouched')
                rollback.assert_not_called()

    def test_active_service_never_gets_compose_rollback_or_restart(self):
        data=self.data();data.update(image_change_requested=True,compose_change_requested=True,image='old-tag')
        with patch.object(r,'service_state',return_value='active'),patch.object(r,'restore_original_image') as restore,patch.object(r.b,'run') as run:
            self.assertEqual(r.recover_after_failure(data,Mock()),'active_or_unknown_left_untouched')
            restore.assert_not_called();run.assert_not_called()


class StagedReloadTests(unittest.TestCase):
    def setUp(self):
        from contextlib import ExitStack
        from test_native_whatsapp_migrate import config_fixture, NUMBERS, GROUP_JIDS

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        config_fixture(self.root)
        self.original = r.migration.read_config(self.root)
        self.prepared = r.migration.prepare(self.original, NUMBERS, GROUP_JIDS, 'list')
        self.relative = r.migration.stage_files(self.root, 'gustavo', self.original, self.prepared)
        (self.root / 'home/gateway_state.json').write_text(
            json.dumps({'platforms': {'whatsapp': {'state': 'connected'}}}))
        self.image = 'sha256:' + '1' * 64
        self.old_policy = r.b.policy_snapshot(config_root=self.root, allow_open_whatsapp=True)
        stage_root = self.root / self.relative / 'staged'
        self.new_policy = r.b.policy_snapshot(config_root=stage_root, allow_open_whatsapp=True)
        self.assertIs(self.old_policy['allow_all_users'], True)
        self.assertIs(self.new_policy['allow_all_users'], False)
        self.commands = []
        self.state = 'active'
        self.runtime = self.info('old', True, 'healthy')
        self.u = Mock()
        self.u.inspect.side_effect = lambda: self.runtime
        self.failed_start = False
        self.health_timeout = False
        stack = ExitStack()
        self.addCleanup(stack.close)
        for module in (r, r.b):
            stack.enter_context(patch.object(module, 'ROOT', self.root))
        probes = {
            'load_updater': self.u, 'operator_script': self.root / 'ops/config_reload.py',
            'setup_ready': True,
            'bridge_state': dict(present=True, status='connected', own_session=True, queue=0,
                                 processes=[dict(pid=42, uid=22001, ticks=9, own_command=True)]),
        }
        for name, value in probes.items():
            stack.enter_context(patch.object(r, name, return_value=value))
        stack.enter_context(patch.object(r, 'service_state', side_effect=lambda: self.state))
        self.idle = stack.enter_context(patch.object(r.b, 'idle_work'))
        self.guardian = stack.enter_context(patch.object(r.subprocess, 'run', return_value=Mock(returncode=0)))
        for name in ('credentials_metadata', 'remove_network', 'restore_acl'):
            stack.enter_context(patch.object(r.b, name))
        stack.enter_context(patch.object(r.b, 'run', side_effect=self.run_command))
        self.snapshot = r.b.policy_snapshot
        stack.enter_context(patch.object(r.b, 'policy_snapshot', side_effect=self.policy_snapshot))
        stack.enter_context(patch.object(r.time, 'sleep'))
        self.journal = self.root / 'private-updates/config-reload-test/journal.json'
        self.journal.parent.mkdir(mode=0o700)
        self.data = dict(kind='same_image_config_reload', authorized_transport_restart=True,
                         label=r.PROFILE.maintenance_prefix + 'reload-test',
                         old_container_id='old', image='image-tag', image_id=self.image,
                         staged=str(self.relative), stage_manifest=json.loads((stage_root / 'manifest.json').read_text()),
                         policy=self.old_policy, staged_policy=self.new_policy, allow_open_whatsapp=True)
        r.b.save(self.journal, self.data)
        self.system_python = '/usr/bin/python3'
        self.system_verifier = self.root / 'ops' / r.VERIFIER.name
        self.system_verifier.parent.mkdir()
        self.system_verifier.write_bytes(r.VERIFIER.read_bytes())
        self.system_verifier.chmod(0o644)
        self.verifier_inodes = {self.system_verifier.stat().st_ino}
        self.verifier_owner = 0
        self.effective = self.exec_entry('/bin/sh', ['/bin/sh', '/fixture/firewall.sh'])
        self.effective += self.exec_entry(self.system_python, [self.system_python, str(self.system_verifier)])
        self.yaml_available = True
        self.verify = Mock()
        real_fstat = os.fstat

        def verifier_metadata(fd):
            metadata = real_fstat(fd)
            if metadata.st_ino not in self.verifier_inodes:
                return metadata
            fields = list(metadata)
            fields[4] = self.verifier_owner
            return os.stat_result(fields)

        stack.enter_context(patch.object(r.os, 'fstat', side_effect=verifier_metadata))

    @staticmethod
    def exec_entry(executable, argv):
        return (f'{{ path={executable} ; argv[]={r.shlex.join(argv)} ; ignore_errors=no ; '
                'start_time=[n/a] ; stop_time=[n/a] ; pid=0 ; code=(null) ; status=0/0 }\n')

    def info(self, container_id, running, health):
        return dict(Id=container_id, Image=self.image, Config=dict(Image='image-tag'),
                    State=dict(Running=running, Health=dict(Status=health)))

    def policy_snapshot(self, **kwargs):
        if kwargs.get('config_root') is not None:
            return self.snapshot(**kwargs)
        return self.new_policy if self.runtime['Id'] == 'staged' else self.old_policy

    def run_command(self, argv, **kwargs):
        current = r.migration.read_config(self.root)
        self.commands.append((argv, current))
        if argv[:2] == ['systemctl', 'show']:
            self.assertEqual(argv, ['systemctl', 'show', r.SERVICE, '--property=ExecStartPre', '--value'])
            return self.effective
        if argv[-2:] == ['-c', 'import yaml']:
            self.assertEqual(argv[1:], ['-I', '-B', '-c', 'import yaml'])
            self.assertLessEqual(kwargs['timeout'], 5)
            if not self.yaml_available:
                raise r.Error('fixture-private-yaml-failure')
            return ''
        if '--config-root' in argv:
            self.assertEqual(current, self.original)
            self.assertEqual(argv[-6:], ['--tenant', 'gustavo', '--image', self.image,
                                        '--config-root', str(self.root / self.relative / 'staged')])
            self.verify(argv)
            return ''
        if argv[:2] == ['systemctl', 'stop']:
            self.state = 'inactive'
            self.runtime['State']['Running'] = False
        elif argv[:2] == ['docker', 'ps']:
            return self.runtime['Id'] if self.runtime['State']['Running'] else ''
        elif argv[:2] == ['docker', 'compose']:
            self.assertIn(self.state, ('inactive', 'failed'))
            self.assertIn(current, (self.original, self.prepared))
            container = 'staged' if current == self.prepared else 'restored'
            self.runtime = self.info(container, False, 'starting')
        elif argv[:2] == ['systemctl', 'start']:
            staged = current == self.prepared
            if self.failed_start and staged:
                self.state = self.failed_start
                # Type=simple can return before the unit finishes failing.
                return ''
            self.state = 'active'
            self.runtime = self.info(self.runtime['Id'], True,
                                     'unhealthy' if self.health_timeout and staged else 'healthy')
        return ''

    def assert_no_window(self):
        self.guardian.assert_not_called()
        self.u.block_panel.assert_not_called()
        self.assertFalse(any(argv[0] == 'iptables' or argv[:2] == ['systemctl', 'stop']
                             for argv, _ in self.commands))

    def assert_refused(self, code, operation):
        with self.assertRaises(r.Error) as caught:
            operation()
        self.assertEqual(str(caught.exception), f'staged_preflight_failed:{code}')
        self.assert_no_window()

    def test_verifier_rejection_precedes_admission_drain_and_stop(self):
        for reject in (self.system_python, r.sys.executable):
            with self.subTest(interpreter=reject):
                def reject_verifier(argv):
                    if argv[0] == reject:
                        raise r.Error('fixture-private-path and phone 15555550123')

                self.verify.side_effect = reject_verifier
                self.assert_refused('verifier_rejected', lambda: r.launch(staged=self.relative))
                self.assert_refused('verifier_rejected', lambda: r.worker(self.journal))
        self.assertEqual(r.migration.read_config(self.root), self.original)

    def test_effective_wrapper_mismatch_refuses_launch_and_worker(self):
        self.system_verifier.write_text('# legacy wrapper\n')
        self.assert_refused('systemd_precheck_not_native_ready', lambda: r.launch(staged=self.relative))
        self.assert_refused('systemd_precheck_not_native_ready', lambda: r.worker(self.journal))
        self.assertEqual([argv[0] for argv, _ in self.commands], ['systemctl', 'systemctl'])

    def test_effective_precheck_missing(self):
        for effective in ('', self.exec_entry('/bin/sh', ['/bin/sh', '/fixture/firewall.sh'])):
            with self.subTest(effective=effective):
                self.effective = effective
                self.assert_refused('systemd_precheck_missing', lambda: r.launch(staged=self.relative))

    def test_system_python_without_yaml_refuses_before_mutation(self):
        self.yaml_available = False
        self.assert_refused('precheck_python_missing_pyyaml', lambda: r.launch(staged=self.relative))
        self.assert_refused('precheck_python_missing_pyyaml', lambda: r.worker(self.journal))
        self.assertEqual([argv[0] for argv, _ in self.commands],
                         ['systemctl', self.system_python, 'systemctl', self.system_python])
        self.verify.assert_not_called()

    def test_effective_verifier_requires_safe_file_metadata(self):
        for mode, owner in ((0o664, 0), (0o646, 0), (0o644, 501)):
            with self.subTest(mode=mode, owner=owner):
                self.system_verifier.chmod(mode)
                self.verifier_owner = owner
                self.assert_refused('systemd_precheck_not_native_ready', lambda: r.worker(self.journal))
        self.verifier_owner = 0
        self.system_verifier.unlink()
        self.system_verifier.symlink_to(r.VERIFIER)
        self.assert_refused('systemd_precheck_not_native_ready', lambda: r.worker(self.journal))
        self.system_verifier.unlink()
        os.mkfifo(self.system_verifier)
        self.assert_refused('systemd_precheck_not_native_ready', lambda: r.worker(self.journal))
        self.verify.assert_not_called()

    def test_each_matching_exec_start_pre_is_checked(self):
        other = self.root / 'second precheck' / r.VERIFIER.name
        other.parent.mkdir()
        other.write_bytes(r.VERIFIER.read_bytes())
        self.verifier_inodes.add(other.stat().st_ino)
        interpreter = '/opt/python/bin/python3'
        self.effective += self.exec_entry(interpreter, [interpreter, '-B', str(other), '--tenant=gustavo'])
        r.staged_preflight(self.relative, self.image)
        args = ['--tenant', 'gustavo', '--image', self.image,
                '--config-root', str(self.root / self.relative / 'staged')]
        self.assertEqual([call.args[0] for call in self.verify.call_args_list], [
            [self.system_python, '-B', str(self.system_verifier), *args],
            [interpreter, '-B', str(other), *args],
            [r.sys.executable, '-B', str(r.VERIFIER), *args],
        ])
        self.assertEqual([argv[0] for argv, _ in self.commands if argv[-2:] == ['-c', 'import yaml']],
                         [self.system_python, interpreter])
        self.verify.reset_mock()
        other.write_text('# legacy wrapper\n')
        self.assert_refused('systemd_precheck_not_native_ready', lambda: r.worker(self.journal))
        self.verify.assert_not_called()

    def test_unsupported_or_wrong_tenant_invocation_is_refused(self):
        for executable, arguments in (
                (self.system_python, [self.system_python, str(self.system_verifier), '--tenant', 'other']),
                ('/bin/sh', ['/bin/sh', '-c', str(self.system_verifier)]),
                ('/bin/echo', ['/bin/echo', str(self.system_verifier)])):
            with self.subTest(executable=executable):
                self.effective = self.exec_entry(executable, arguments)
                self.assert_refused('systemd_precheck_not_native_ready', lambda: r.worker(self.journal))
        self.verify.assert_not_called()

    def test_verifier_timeout_has_own_code(self):
        self.verify.side_effect = r.subprocess.TimeoutExpired(
            '/fixture/private-argv', 55, output='15555550123')
        self.assert_refused('verifier_timeout', lambda: r.worker(self.journal))

    def test_staged_policy_snapshot_failure_has_own_code(self):
        with patch.object(r.b, 'policy_snapshot', side_effect=r.Error('fixture-private-policy')):
            self.assert_refused('policy_snapshot_failed', lambda: r.staged_preflight(self.relative, self.image))

    def test_staged_legacy_config_has_own_code(self):
        self.relative = r.migration.stage_files(self.root, 'gustavo', self.original, self.original)
        self.assert_refused('staged_config_is_not_native', lambda: r.launch(staged=self.relative))
        self.assertFalse(self.commands)

    def test_non_object_stage_manifest_is_invalid(self):
        (self.root / self.relative / 'staged/manifest.json').write_text('["fixture-private-manifest"]')
        self.assert_refused('stage_invalid', lambda: r.worker(self.journal))
        self.assertFalse(self.commands)

    def test_staged_files_changed_during_verification_have_own_code(self):
        def change_stage(argv):
            env = self.root / self.relative / 'staged/config/runtime.env'
            env.write_text(env.read_text() + '# fixture-private-change\n')

        self.verify.side_effect = change_stage
        self.assert_refused('staged_config_changed_during_preflight', lambda: r.worker(self.journal))

    def test_launch_and_worker_both_verify_before_a_successful_window(self):
        socket_root = self.root / 'sockets'
        socket_root.mkdir()

        def run_worker(argv):
            r.worker(Path(argv[-1]))
            return Mock(returncode=0)

        self.guardian.side_effect = run_worker
        with (patch.object(r.b, 'SOCKET_ROOT', socket_root),
              patch.object(r.os, 'getxattr', return_value=None, create=True),
              patch('builtins.print')):
            r.launch(staged=self.relative)
        systemctl_verbs = [argv[1] for argv, _ in self.commands if argv[0] == 'systemctl']
        self.assertEqual(systemctl_verbs, ['show', 'show', 'stop', 'start'])
        self.u.block_panel.assert_called_once()
        self.assertEqual(r.migration.read_config(self.root), self.prepared)

    def test_readonly_staged_observation_reports_ready_or_fixed_refusal(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from itertools import chain, repeat

        for ready in (True, False):
            with self.subTest(ready=ready):
                self.yaml_available = ready
                out = StringIO()
                fixture_uid = os.geteuid()
                with (patch.object(r, 'use_profile'),
                      patch.object(r.os, 'geteuid', side_effect=chain([0], repeat(fixture_uid))),
                      patch.object(r, 'inspect_runtime', return_value=self.runtime),
                      patch.object(r.sys, 'argv', ['config_reload.py', '--tenant', 'gustavo',
                                                   '--staged', str(self.relative)]),
                      redirect_stdout(out)):
                    result = r.main()
                observation = json.loads(out.getvalue())
                self.assertIs(observation['read_only'], True)
                self.assertIs(observation['systemd_precheck_ready'], ready)
                if ready:
                    self.assertIsNone(result)
                    self.assertNotIn('staged_preflight_error', observation)
                else:
                    self.assertEqual(result, 1)
                    self.assertEqual(observation['staged_preflight_error'],
                                     'staged_preflight_failed:precheck_python_missing_pyyaml')
                self.assertNotIn('fixture-private', out.getvalue())
                self.assert_no_window()
                self.assertEqual(r.migration.read_config(self.root), self.original)

    def test_staged_hash_is_rechecked_before_admissions(self):
        env = self.root / self.relative / 'staged/config/runtime.env'
        env.write_text(env.read_text() + '# alterado\n')
        self.assert_refused('stage_invalid', lambda: r.worker(self.journal))
        self.assertFalse(self.commands)

    def test_stale_stage_does_not_overwrite_new_live_config(self):
        env = self.root / 'home/.env'
        env.write_text(env.read_text() + 'UNRELATED=changed\n')
        self.assert_refused('live_config_changed_since_staging', lambda: r.worker(self.journal))
        self.assertFalse(self.commands)

    def test_swap_occurs_after_stop_before_create_and_allow_all_change_is_expected(self):
        (self.root / 'home/.env').chmod(0o640)
        metadata = (self.root / 'home/.env').stat()
        r.worker(self.journal)
        self.assertTrue(r.load(self.journal)['success'])
        stopped = next(files for argv, files in self.commands if argv[:2] == ['systemctl', 'stop'])
        created = next(files for argv, files in self.commands if argv[:2] == ['docker', 'compose'])
        self.assertEqual(stopped, self.original)
        self.assertEqual(created, self.prepared)
        self.assertEqual(r.migration.read_config(self.root), self.prepared)
        current = (self.root / 'home/.env').stat()
        for attr in ('st_uid', 'st_gid', 'st_mode'):
            self.assertEqual(getattr(metadata, attr), getattr(current, attr))
        self.assertEqual(r.migration.read_config(self.journal.parent / 'original'), self.original)

    def test_failed_start_restores_old_files_recreates_original_and_starts_service(self):
        self.failed_start = 'failed'
        with self.assertRaisesRegex(r.Error, 'staged_service_did_not_start'):
            r.worker(self.journal)
        self.assertEqual([files for argv, files in self.commands if argv[:2] == ['docker', 'compose']],
                         [self.prepared, self.original])
        self.assertEqual([files for argv, files in self.commands if argv[:2] == ['systemctl', 'start']],
                         [self.prepared, self.original])
        self.assertEqual(self.state, 'active')
        self.assertEqual(r.migration.read_config(self.root), self.original)
        final = r.load(self.journal)
        self.assertEqual(final['service_recovery'], 'original_config_restored_service_started')
        self.assertFalse(final['cleanup_failures'])
        starts = len(self.commands)
        r.cleanup(self.journal)
        self.assertEqual(len(self.commands), starts)

    def test_auto_restart_after_precheck_failure_is_cancelled_before_restore(self):
        self.failed_start = 'activating'
        with patch.object(r.time, 'monotonic', side_effect=[0, 1, 91, 92, 93]):
            with self.assertRaisesRegex(r.Error, 'same_image_reload_health_timeout'):
                r.worker(self.journal)
        self.assertEqual(sum(argv[:2] == ['systemctl', 'stop'] for argv, _ in self.commands), 2)
        self.assertEqual(r.migration.read_config(self.root), self.original)
        self.assertEqual(self.state, 'active')

    def test_partial_swap_recovers_the_whole_set(self):
        original_replace = r.migration.replace_file
        path = self.root / 'home/.env'

        def interrupted(destination, raw, **metadata):
            if destination == path and raw == self.prepared['home/.env']:
                raise OSError('fixture swap failure')
            original_replace(destination, raw, **metadata)

        with patch.object(r.migration, 'replace_file', side_effect=interrupted):
            with self.assertRaises(OSError):
                r.worker(self.journal)
        self.assertEqual(r.migration.read_config(self.root), self.original)
        self.assertEqual(self.state, 'active')
        self.assertEqual(r.load(self.journal)['service_recovery'], 'original_config_restored_service_started')

    def test_health_timeout_recovers_only_when_active_runtime_is_proven_idle(self):
        self.health_timeout = True
        with patch.object(r.time, 'monotonic', side_effect=[0, 1, 91, 92]):
            with self.assertRaisesRegex(r.Error, 'same_image_reload_health_timeout'):
                r.worker(self.journal)
        self.assertEqual(self.state, 'active')
        self.assertEqual(r.migration.read_config(self.root), self.original)

    def test_health_timeout_leaves_busy_runtime_intact_for_operator(self):
        self.health_timeout = True

        def busy_when_new(*args, **kwargs):
            if self.runtime['Id'] == 'staged':
                raise r.Error('gateway_busy')

        self.idle.side_effect = busy_when_new
        with patch.object(r.time, 'monotonic', side_effect=[0, 1, 91, 92]):
            with self.assertRaisesRegex(r.Error, 'same_image_reload_health_timeout'):
                r.worker(self.journal)
        self.assertEqual(sum(argv[:2] == ['systemctl', 'stop'] for argv, _ in self.commands), 1)
        self.assertEqual(r.migration.read_config(self.root), self.prepared)
        self.assertEqual(r.load(self.journal)['service_recovery'], 'active_or_unknown_left_untouched')

    def test_readonly_mode_names_cron_window_before_any_mutation(self):
        from contextlib import redirect_stdout
        from io import StringIO

        jobs = self.root / 'home/cron/jobs.json'
        jobs.parent.mkdir()
        jobs.write_text(json.dumps({'jobs': [
            dict(name='Resumo diário', schedule={'expr': '30 8 * * *'}, enabled=True,
                 next_run_at='2099-01-01T08:30:00-03:00', prompt='fixture-private-prompt'),
            dict(name='Pausada', enabled=False),
        ]}))
        out = StringIO()
        with (patch.object(r, 'use_profile'), patch.object(r.os, 'geteuid', return_value=0),
              patch.object(r.sys, 'argv', ['config_reload.py', '--tenant', 'gustavo']),
              redirect_stdout(out)):
            r.main()
        observation = json.loads(out.getvalue())
        self.assertTrue(observation['requires_allow_scheduled_cron_window'])
        self.assertEqual(observation['scheduled_cron'], [
            dict(name='Resumo diário', schedule='30 8 * * *', next_run_at='2099-01-01T08:30:00-03:00', timezone=None),
        ])
        self.assertNotIn('fixture-private-prompt', out.getvalue())
        self.assertFalse(self.commands)
