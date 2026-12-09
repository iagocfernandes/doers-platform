import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

spec=importlib.util.spec_from_file_location('tenant_update',Path(__file__).with_name('update-runtime.py'))
update=importlib.util.module_from_spec(spec);spec.loader.exec_module(update)

class UpdateTests(unittest.TestCase):
    def state(self):
        return {'updated_at':'2026-11-16T00:00:00+00:00','gateway_state':'running','restart_requested':False,
                'active_agents':0,'active_work':None,'platforms':{'api_server':{'state':'connected','metrics':{'active_runs':0}}}}
    def test_gateway_preflight_accepts_only_fresh_idle_state(self):
        state=self.state();now=1763251200
        from datetime import datetime
        now=datetime.fromisoformat(state['updated_at']).timestamp()
        update.gateway_idle(state,now)
        for field,value in (('active_agents',1),('active_work',[{}]),('restart_requested',True)):
            other=dict(state,**{field:value})
            with self.assertRaises(update.UpdateError):update.gateway_idle(other,now)
        with self.assertRaises(update.UpdateError):update.gateway_idle(state,now+61)
    def test_connected_external_channel_requires_separate_drain(self):
        state=self.state();state['platforms']['whatsapp']={'state':'connected'}
        from datetime import datetime
        with self.assertRaises(update.UpdateError):update.gateway_idle(state,datetime.fromisoformat(state['updated_at']).timestamp())

    def test_cli_selects_tenant_before_read_only_preflight(self):
        original=update.PROFILE
        self.addCleanup(update.use_profile,original)
        profile=SimpleNamespace(
            slug='exemplo',uid=22002,gid=987,subnet='172.31.241.0/24',
            base_image='doers-exemplo-runtime:fixture-v1',root=Path('/srv/doers/tenants/exemplo'),
            run_dir=Path('/run/doers-exemplo'),chain='DOERS-EXEMPLO',network='doers-exemplo-private',
            container='doers-exemplo-runtime',unit='doers-exemplo.service')
        with patch.object(sys,'argv',['update-runtime.py','--tenant','exemplo']),patch.object(update,'load_profile',return_value=profile) as load,patch.object(update.os,'geteuid',return_value=0),patch.object(update,'preflight',return_value={'idle':True}):
            update.main()
        load.assert_called_once_with('exemplo')
        self.assertEqual(update.ROOT,profile.root)
        self.assertEqual(update.CONTAINER,'doers-exemplo-runtime')
    def test_env_update_preserves_other_values_and_refuses_duplicate_key(self):
        raw='OTHER=kept\nTENANT_IMAGE=old\n'
        self.assertEqual(update.env_replace(raw,'TENANT_IMAGE','new'),'OTHER=kept\nTENANT_IMAGE=new\n')
        with self.assertRaises(update.UpdateError):update.env_replace('X=a\nX=b\n','X','c')
    def test_manifest_detects_changed_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'backend').mkdir();(root/'deploy/tenants').mkdir(parents=True)
            (root/'backend/example.py').write_text('pass\n');(root/'deploy/tenants/Dockerfile.release').write_text('FROM fixture\n')
            commit='a'*40;manifest={'commit':commit,'files':update.source_files(root)}
            (root/'source-manifest.json').write_text(json.dumps(manifest));update.verify_manifest(root,commit)
            (root/'backend/example.py').write_text('changed\n')
            with self.assertRaises(update.UpdateError):update.verify_manifest(root,commit)
    def test_partial_env_write_is_rolled_back_if_compose_write_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'config').mkdir();runtime=root/'config/runtime.env';compose=root/'config/compose.env'
            runtime.write_text('OTHER=kept\n');compose.write_text('TENANT_IMAGE=old-tag\n')
            real_atomic=update.atomic_private;failed=False;calls=[]
            def atomic(path,raw,uid,gid):
                nonlocal failed
                if path==compose and '-catalog' in raw and not failed:
                    failed=True;raise update.UpdateError('fixture_write_failed')
                real_atomic(path,raw,os.getuid(),os.getgid())
            def command(argv,**kw):
                calls.append(argv)
                if argv[:3]==['docker','image','inspect']:return update.BASE
                if argv[:2]==['docker','inspect']:return 'old-tag\n'
                return 'isolated_tests_passed 8\n'
            restore=Mock()
            with patch.object(update,'ROOT',root),patch.object(update,'verify_manifest'),patch.object(update,'preflight',return_value={'image_id':'old'}),patch.object(update,'inspect',return_value={'Image':'old'}),patch.object(update,'command',side_effect=command),patch.object(update,'key_from_file',return_value='fixture-secret'),patch.object(update,'block_panel',return_value=restore),patch.object(update,'atomic_private',side_effect=atomic),patch.object(update,'wait_healthy') as healthy,patch.object(update.time,'sleep'):
                with self.assertRaises(update.UpdateError):update.apply(root,'a'*40,Path('fixture-key'))
                healthy.assert_called_once_with('old-tag')
            self.assertEqual(runtime.read_text(),'OTHER=kept\n');self.assertEqual(compose.read_text(),'TENANT_IMAGE=old-tag\n')
            restore.assert_called_once_with()
            self.assertIn(['systemctl','restart','doers-gustavo.service'],calls)
            inspections=[argv for argv in calls if argv[:3]==['docker','image','inspect']]
            self.assertEqual(len(inspections),2)
            self.assertTrue(all(argv[3]==update.BASE_IMAGE for argv in inspections))
            build=next(argv for argv in calls if argv[:2]==['docker','build'])
            self.assertIn('TENANT_BASE_IMAGE='+update.BASE_IMAGE,build)
            self.assertNotIn('TENANT_BASE_IMAGE='+update.BASE,build)
            testing=next(argv for argv in calls if argv[:2]==['docker','run'])
            self.assertIn('/opt/platform/dist:size=1m,mode=0555',testing)
            self.assertIn('none',testing)
            self.assertIn('--read-only',testing)

    def test_base_tag_change_during_build_aborts_before_maintenance(self):
        replies=iter([update.BASE,'', 'sha256:changed'])
        with patch.object(update,'verify_manifest'),patch.object(update,'preflight',return_value={'image_id':'old'}),patch.object(update,'command',side_effect=lambda *a,**k:next(replies)),patch.object(update,'block_panel') as block:
            with self.assertRaises(update.UpdateError) as failure:update.apply(Path('/fixture'),'a'*40)
            self.assertEqual(str(failure.exception),'base_v6_image_mismatch')
            block.assert_not_called()

    def test_second_tenant_drives_all_runtime_names_and_ids(self):
        original=update.PROFILE
        self.addCleanup(update.use_profile,original)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'config').mkdir()
            (root/'config/runtime.env').write_text('OTHER=kept\n')
            (root/'config/compose.env').write_text('TENANT_IMAGE=old-tag\n')
            profile=SimpleNamespace(
                slug='exemplo',uid=22002,gid=987,subnet='172.31.241.0/24',
                base_image='doers-exemplo-runtime:fixture-v1',root=root,
                run_dir=Path(tmp)/'run-doers-exemplo',chain='DOERS-EXEMPLO',
                network='doers-exemplo-private',container='doers-exemplo-runtime',
                unit='doers-exemplo.service')
            update.use_profile(profile)
            calls=[]
            real_atomic=update.atomic_private
            def command(argv,**kw):
                calls.append(argv)
                if argv[:3]==['docker','image','inspect']:return 'sha256:example-base\n'
                if argv[:2]==['docker','inspect']:return 'old-tag\n'
                return 'isolated_tests_passed 8\n'
            def atomic(path,raw,uid,gid):
                real_atomic(path,raw,os.getuid(),os.getgid())
            with patch.object(update,'verify_manifest'),patch.object(update,'preflight',return_value={'image_id':'old'}),patch.object(update,'inspect',return_value={'Image':'old'}),patch.object(update,'command',side_effect=command),patch.object(update,'block_panel',return_value=Mock()),patch.object(update,'atomic_private',side_effect=atomic),patch.object(update,'wait_healthy',return_value={'Image':'new-id'}),patch.object(update.time,'sleep'):
                update.apply(root,'a'*40)
            build=next(argv for argv in calls if argv[:2]==['docker','build'])
            self.assertIn('TENANT_BASE_IMAGE=doers-exemplo-runtime:fixture-v1',build)
            self.assertIn('TENANT_UID=22002',build);self.assertIn('TENANT_GID=987',build)
            self.assertIn('doers-exemplo-runtime:'+('a'*12)+'-catalog',build)
            isolated=next(argv for argv in calls if argv[:2]==['docker','run'])
            self.assertEqual(isolated[isolated.index('--user')+1],'22002:987')
            self.assertIn(['systemctl','restart','doers-exemplo.service'],calls)
            health=next(argv for argv in calls if argv[:2]==['docker','exec'])
            self.assertEqual(health[2],'doers-exemplo-runtime')

    def test_fatal_whatsapp_exception_requires_confirmed_absent_bridge(self):
        state=self.state();state['platforms']['whatsapp']={'state':'fatal','error_code':'adapter_unavailable'}
        from datetime import datetime
        now=datetime.fromisoformat(state['updated_at']).timestamp()
        with self.assertRaises(update.UpdateError):update.gateway_idle(state,now)
        update.gateway_idle(state,now,disconnected_whatsapp=True)
        state['platforms']['whatsapp']['state']='connected'
        with self.assertRaises(update.UpdateError):update.gateway_idle(state,now,disconnected_whatsapp=True)
        state['platforms']['whatsapp']={'state':'fatal','error_code':'different_error'}
        with self.assertRaises(update.UpdateError):update.gateway_idle(state,now,disconnected_whatsapp=True)
