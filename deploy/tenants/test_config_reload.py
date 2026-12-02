import importlib.util,json,os,tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock,call,patch

spec=importlib.util.spec_from_file_location('reload_ops',Path(__file__).with_name('config_reload.py'))
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)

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
            self.assertIn('ALLOW_LEGACY_COPIED_DRAIN=True',r.b.PROBE)
            r.configure_legacy_drain(False)
            self.assertEqual(r.b.PROBE,r._DEFAULT_BRIDGE_PROBE)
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
                self.assertEqual(guard[-3:], [str(Path(r.__file__).with_name('verify_native_whatsapp.py')),
                                               '--image', 'sha256:'+'c'*64])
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
