import importlib.util
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock,patch

spec=importlib.util.spec_from_file_location('maintenance',Path(__file__).with_name('transport_update.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
m.use_profile(m.load_profile('gustavo'))

class TransportTests(unittest.TestCase):
    def access_fixture(self, root, states=()):
        (root/'home').mkdir(exist_ok=True)
        (root/'state').mkdir(exist_ok=True)
        (root/'home/gateway_state.json').write_text(json.dumps({'platforms':{}}))
        path=root/'state/whatsapp-access.sqlite'
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE wa_inbox(scope TEXT,key TEXT,epoch INTEGER,payload TEXT,state TEXT,created REAL)')
            db.executemany('INSERT INTO wa_inbox VALUES (?,?,?,?,?,?)',
                [('fixture',str(index),1,'private payload must never be read',state,0) for index,state in enumerate(states)])
        u=Mock();u.sqlite_counts.return_value={}
        return path,u

    def test_whatsapp_access_missing_database_passes_without_creating_one(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'home').mkdir()
            (root/'home/gateway_state.json').write_text(json.dumps({'platforms':{}}))
            u=Mock();u.sqlite_counts.return_value={}
            with patch.object(m,'ROOT',root):m.idle_work(u)
            self.assertFalse((root/'state/whatsapp-access.sqlite').exists())
            u.gateway_idle.assert_called_once()

    def computer_control_fixture(self,root,viewer):
        (root/'home').mkdir();(root/'state/provider').mkdir(parents=True)
        (root/'home/gateway_state.json').write_text(json.dumps({'platforms':{}}))
        with sqlite3.connect(root/'state/provider/computer-control.sqlite') as db:
            db.execute('CREATE TABLE grants(viewer TEXT)');db.execute('INSERT INTO grants VALUES (?)',(viewer,))
        u=Mock();u.sqlite_counts.return_value={}
        return u

    def test_computer_control_database_is_not_read_as_provider_attempts(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);u=self.computer_control_fixture(root,None)
            with patch.object(m,'ROOT',root):m.idle_work(u)
            self.assertNotIn('computer-control.sqlite',' '.join(str(c.args[0]) for c in u.sqlite_counts.call_args_list))

    def test_computer_control_live_viewer_blocks_maintenance(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);u=self.computer_control_fixture(root,'viewer')
            with patch.object(m,'ROOT',root):
                with self.assertRaisesRegex(m.MaintenanceError,'office_desktop_in_use'):m.idle_work(u)

    def test_cron_window_asks_live_gateway_and_blocks_when_busy(self):
        for answer,error in (('busy','live_gateway_busy'),('unknown','live_gateway_work_unknown')):
            with self.subTest(answer=answer),tempfile.TemporaryDirectory() as folder:
                root=Path(folder);(root/'home').mkdir()
                (root/'home/gateway_state.json').write_text(json.dumps({'pid':42,'platforms':{}}))
                u=Mock();u.sqlite_counts.return_value={}
                with patch.object(m,'ROOT',root),patch.object(m,'run',return_value=answer+'\n') as run:
                    with self.assertRaisesRegex(m.MaintenanceError,error):m.idle_work(u,allow_scheduled_cron_window=True)
                self.assertEqual(run.call_args.args[0][-1],'42')
                u.gateway_idle.assert_not_called()

    def test_cron_window_live_idle_overrides_stale_aggregate(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'home').mkdir()
            (root/'home/gateway_state.json').write_text(json.dumps({'pid':42,'active_agents':1,'platforms':{}}))
            u=Mock();u.sqlite_counts.return_value={}
            with patch.object(m,'ROOT',root),patch.object(m,'run',return_value='idle\n'):
                m.idle_work(u,allow_scheduled_cron_window=True)
            self.assertEqual(u.gateway_idle.call_args.args[0]['active_agents'],0)

    def test_cron_window_requires_known_gateway_pid(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'home').mkdir()
            (root/'home/gateway_state.json').write_text(json.dumps({'platforms':{}}))
            with patch.object(m,'ROOT',root):
                with self.assertRaisesRegex(m.MaintenanceError,'live_gateway_pid_unknown'):m.idle_work(Mock(),allow_scheduled_cron_window=True)

    def test_whatsapp_access_queued_running_block_maintenance(self):
        for state in ('queued','running'):
            with self.subTest(state=state),tempfile.TemporaryDirectory() as folder:
                root=Path(folder);_path,u=self.access_fixture(root,('delivered',state))
                with patch.object(m,'ROOT',root):
                    with self.assertRaisesRegex(m.MaintenanceError,'whatsapp_access_work_pending'):m.idle_work(u)
                u.gateway_idle.assert_not_called()

    def test_whatsapp_access_terminal_states_only_counted_readonly(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path,u=self.access_fixture(root,('delivered','failed','revoked','interrupted','access_updated','access_updated_delivery_unconfirmed'))
            connect=sqlite3.connect;queries=[]
            def observed_connect(*args,**kwargs):
                self.assertEqual(args[0],path.as_uri()+'?mode=ro')
                self.assertEqual(kwargs,{'uri':True,'timeout':3})
                db=connect(*args,**kwargs);db.set_trace_callback(queries.append);return db
            with patch.object(m,'ROOT',root),patch.object(m.sqlite3,'connect',side_effect=observed_connect):m.idle_work(u)
            self.assertEqual(queries,['SELECT state,count(*) FROM wa_inbox GROUP BY state'])
            self.assertNotIn('payload',' '.join(queries))
            u.gateway_idle.assert_called_once()

    def test_whatsapp_access_committed_wal_queue_blocks_maintenance(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path,u=self.access_fixture(root)
            with sqlite3.connect(path) as producer:
                self.assertEqual(producer.execute('PRAGMA journal_mode=WAL').fetchone()[0],'wal')
                producer.execute("INSERT INTO wa_inbox VALUES ('fixture','wal-job',1,'private','queued',0)")
                producer.commit()
                self.assertTrue(Path(str(path)+'-wal').exists())
                with patch.object(m,'ROOT',root):
                    with self.assertRaisesRegex(m.MaintenanceError,'whatsapp_access_work_pending'):m.idle_work(u)

    def test_whatsapp_access_unknown_or_unreadable_schema_fails_closed(self):
        for state in ('unexpected',None):
            with self.subTest(state=state),tempfile.TemporaryDirectory() as folder:
                root=Path(folder);path,u=self.access_fixture(root,(state,))
                with patch.object(m,'ROOT',root):
                    with self.assertRaisesRegex(m.MaintenanceError,'whatsapp_access_state_unknown'):m.idle_work(u)
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path,u=self.access_fixture(root)
            with sqlite3.connect(path) as db:db.execute('DROP TABLE wa_inbox')
            with patch.object(m,'ROOT',root):
                with self.assertRaisesRegex(m.MaintenanceError,'whatsapp_access_state_unknown'):m.idle_work(u)

    def test_live_gateway_query_is_unscoped_and_refuses_busy_or_unknown_replies(self):
        for reply, error in (('idle\n', None), ('busy\n', 'live_gateway_busy'), ('unknown\n', 'live_gateway_work_unknown')):
            with self.subTest(reply=reply), patch.object(m, 'run', return_value=reply) as run:
                if error:
                    with self.assertRaisesRegex(m.MaintenanceError, error):
                        m.require_live_gateway_idle(23)
                else:
                    m.require_live_gateway_idle(23)
                command = run.call_args.args[0]
                self.assertEqual(command[:4], ['docker', 'exec', m.CONTAINER, '/opt/tenant-venv/bin/python3'])
                self.assertEqual(command[-1], '23')
                self.assertIn("query_active_work(Path('/tenant/home'), None, pid, 6)", command[-2])
        with self.assertRaisesRegex(m.MaintenanceError, 'live_gateway_pid_unknown'):
            m.require_live_gateway_idle(True)

    def test_only_confirmed_live_idle_replaces_an_old_aggregate_without_explicit_work(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);_path,u=self.access_fixture(root)
            state=root/'home/gateway_state.json'
            snapshot={'pid':23,'active_agents':1,'active_work':None,'platforms':{}}
            state.write_text(json.dumps(snapshot))
            with patch.object(m,'ROOT',root),patch.object(m,'require_live_gateway_idle') as live_idle:
                m.idle_work(u)
                self.assertEqual(u.gateway_idle.call_args.args[0]['active_agents'],1)
                live_idle.assert_not_called()
                m.idle_work(u,allow_scheduled_cron_window=True)
                live_idle.assert_called_once_with(23)
                self.assertEqual(u.gateway_idle.call_args.args[0]['active_agents'],0)
                self.assertEqual(json.loads(state.read_text()),snapshot)
                state.write_text(json.dumps(dict(snapshot,active_work=[{'kind':'cron'}])))
                m.idle_work(u,allow_scheduled_cron_window=True)
                self.assertEqual(u.gateway_idle.call_args.args[0]['active_agents'],1)

    @patch.object(m,'require_live_gateway_idle')
    def test_scheduled_cron_opt_in_preserves_the_file_and_default_guard(self, _live_idle):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);_path,u=self.access_fixture(root)
            cron=root/'home/cron/jobs.json';cron.parent.mkdir()
            content=json.dumps({'jobs':[{'enabled':False},
                {'enabled':True,'state':'scheduled','next_run_at':'2026-12-03T06:45:00-03:00'}]})
            cron.write_text(content)
            with patch.object(m,'ROOT',root),patch.object(m,'datetime',wraps=datetime) as clock:
                clock.now.return_value=datetime(2026,12,2,23,tzinfo=timezone.utc)
                with self.assertRaisesRegex(m.MaintenanceError,'cron_requires_separate_drain'):m.idle_work(u)
                m.idle_work(u,allow_scheduled_cron_window=True)
            self.assertEqual(cron.read_text(),content)

    @patch.object(m,'require_live_gateway_idle')
    def test_scheduled_cron_opt_in_rejects_dangerous_or_unknown_jobs(self, _live_idle):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);_path,u=self.access_fixture(root)
            cron=root/'home/cron/jobs.json';cron.parent.mkdir()
            safe={'enabled':True,'state':'scheduled','next_run_at':'2026-12-02T23:10:01Z'}
            with patch.object(m,'ROOT',root),patch.object(m,'datetime',wraps=datetime) as clock:
                clock.now.return_value=datetime(2026,12,2,23,tzinfo=timezone.utc)
                for job in (None,{},dict(safe,enabled='true'),dict(safe,state='running'),
                            dict(safe,state='error'),dict(safe,next_run_at=None),
                            dict(safe,next_run_at='invalid'),dict(safe,next_run_at='2026-12-03T03:40:00'),
                            dict(safe,next_run_at='2026-12-02T20:10:00-03:00'),
                            dict(safe,next_run_at='2026-12-02T23:01:00Z'),
                            dict(safe,next_run_at='2026-12-02T22:55:00Z')):
                    with self.subTest(job=job):
                        cron.write_text(json.dumps({'jobs':[safe,job]}))
                        # Rotina em execução recebe o código mais específico da main.
                        expected='cron_work_pending' if isinstance(job,dict) and job.get('state')=='running' else 'cron_requires_separate_drain'
                        with self.assertRaisesRegex(m.MaintenanceError,expected):
                            m.idle_work(u,allow_scheduled_cron_window=True)
                cron.write_text('{}')
                with self.assertRaisesRegex(m.MaintenanceError,'cron_requires_separate_drain'):
                    m.idle_work(u,allow_scheduled_cron_window=True)

    @patch.object(m,'require_live_gateway_idle')
    def test_desktop_viewer_blocks_maintenance_even_with_cron_opt_in(self, _live_idle):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);_path,u=self.access_fixture(root)
            desktop=root/'state/provider/computer-control.sqlite';desktop.parent.mkdir()
            with sqlite3.connect(desktop) as db:
                db.execute('CREATE TABLE grants (viewer TEXT)')
                db.execute('INSERT INTO grants VALUES (NULL)')
            with patch.object(m,'ROOT',root):
                m.idle_work(u,allow_scheduled_cron_window=True)
                self.assertNotIn(desktop,[call.args[0] for call in u.sqlite_counts.call_args_list])
                with sqlite3.connect(desktop) as db:
                    db.execute('UPDATE grants SET viewer=?',('fixture-viewer',))
                with self.assertRaisesRegex(m.MaintenanceError,'office_desktop_in_use'):
                    m.idle_work(u,allow_scheduled_cron_window=True)

    def test_open_intake_requires_explicit_operator_authorization(self):
        data=dict(enabled=True,dm_policy='open',group_policy='open',mode='bot',
            allow_from_count=1,allowed_users_count=0,group_allow_from_count=0,group_allowed_users_count=0)
        with patch.object(m,'run',return_value=json.dumps(data)):
            with self.assertRaises(m.MaintenanceError):m.policy_snapshot()
            self.assertEqual(m.policy_snapshot(allow_open_whatsapp=True),data)
        data['dm_policy']='unknown'
        with patch.object(m,'run',return_value=json.dumps(data)):
            with self.assertRaises(m.MaintenanceError):m.policy_snapshot(allow_open_whatsapp=True)
        data.update(dm_policy='pairing',group_policy='disabled',allow_all_users=True)
        with patch.object(m,'run',return_value=json.dumps(data)):
            with self.assertRaises(m.MaintenanceError):m.policy_snapshot()
            self.assertEqual(m.policy_snapshot(allow_open_whatsapp=True),data)
    def process(self):return dict(pid=12,uid=22001,ticks=1234,own_command=True)
    def journal(self,**kw):return dict(label='doers-gustavo-maint-fixture',original_acl=None,original_mode=0o750,source='/fixture',acl_armed=True,transport_close_requested=False,success=False,**kw)
    def test_insert_rules_precede_docker_return_and_scope_both_directions(self):
        rules=m.rules('doers-gustavo-maint-fixture')
        self.assertEqual(len(rules),2)
        for command,direction in zip(rules,('-s','-d')):
            self.assertEqual(command[:6],['iptables','-w','3','-I','DOCKER-USER','1'])
            self.assertIn(direction,command);self.assertIn('172.31.240.0/24',command)
            chain=['RETURN'];chain.insert(int(command[5])-1,'DROP')
            self.assertEqual(chain,['DROP','RETURN'])
    def test_cleanup_verifies_absence_and_checks_both_directions_after_fault(self):
        with patch.object(m.subprocess,'run',side_effect=[subprocess.TimeoutExpired('iptables',10),Mock(returncode=0),Mock(returncode=1)]) as run:
            with self.assertRaises(m.MaintenanceError):m.remove_network('doers-gustavo-maint-fixture')
            self.assertEqual(run.call_count,3)
            self.assertEqual(run.call_args_list[-1].args[0][3],'-C')
            self.assertIn('-d',run.call_args_list[-1].args[0])
    def test_deleted_rule_still_present_is_cleanup_failure(self):
        with patch.object(m.subprocess,'run',return_value=Mock(returncode=0)):
            with self.assertRaises(m.MaintenanceError):m.remove_network('doers-gustavo-maint-fixture')
    def test_absent_rules_are_idempotent(self):
        with patch.object(m.subprocess,'run',return_value=Mock(returncode=1)) as run:
            m.remove_network('doers-gustavo-maint-fixture');self.assertEqual(run.call_count,4)
    def test_nonempty_queue_blocks_before_transport_close(self):
        state=dict(present=True,status='connected',own_session=True,queue=1,processes=[self.process()])
        with patch.object(m,'bridge_state',return_value=state),patch.object(m,'run') as run:
            with self.assertRaises(m.MaintenanceError):m.close_transport(self.process())
            run.assert_not_called()
    def test_cross_pid_uid_fingerprint_and_foreign_session_rejected(self):
        p=self.process();m.validate_process(p,p)
        for field,value in (('pid',13),('ticks',555),('uid',0),('own_command',False)):
            with self.assertRaises(m.MaintenanceError):m.validate_process(dict(p,**{field:value}),p)
        with self.assertRaises(m.MaintenanceError):m.connected_empty(dict(present=True,status='connected',own_session=False,queue=0,processes=[p]))
    def test_network_cleanup_failure_does_not_skip_acl_restore(self):
        data=self.journal()
        with patch.object(m,'read_journal',return_value=data),patch.object(m,'remove_network',side_effect=RuntimeError()),patch.object(m,'restore_acl') as restore,patch.object(m,'save'):
            with self.assertRaises(m.MaintenanceError):m.cleanup(Path('/fixture/journal.json'))
            restore.assert_called_once_with(data)
    def test_completed_rollback_is_not_repeated_by_guardian(self):
        data=self.journal();data.update(transport_close_requested=True,rollback_completed=True)
        with patch.object(m,'read_journal',return_value=data),patch.object(m,'remove_network'),patch.object(m,'restore_acl'),patch.object(m,'rollback') as rollback,patch.object(m,'save'):
            m.cleanup(Path('/fixture/journal.json'));rollback.assert_not_called()
    def test_rollback_failure_still_restores_network_and_acl(self):
        data=self.journal();data['transport_close_requested']=True
        with patch.object(m,'read_journal',return_value=data),patch.object(m,'remove_network') as network,patch.object(m,'restore_acl') as restore,patch.object(m,'updater'),patch.object(m,'rollback',side_effect=RuntimeError()),patch.object(m,'save'):
            with self.assertRaises(m.MaintenanceError):m.cleanup(Path('/fixture/journal.json'))
            network.assert_called_once();restore.assert_called_once()
    def test_reopen_protocol_has_eof_and_size_bounds(self):
        self.assertIn("assert chunk, 'broker_eof'",m.REOPEN)
        self.assertIn('len(r)<=1048576',m.REOPEN)

    def test_cleanup_twice_rolls_back_only_once(self):
        data=self.journal();data['transport_close_requested']=True
        with patch.object(m,'read_journal',return_value=data),patch.object(m,'remove_network'),patch.object(m,'restore_acl'),patch.object(m,'updater'),patch.object(m,'rollback',return_value=True) as rollback,patch.object(m,'save'):
            m.cleanup(Path('/fixture/journal.json'));m.cleanup(Path('/fixture/journal.json'))
            rollback.assert_called_once()
    def test_authenticated_flag_cannot_be_forged_or_ignored_when_present(self):
        state=dict(present=True,status='connected',own_session=True,queue=0,processes=[self.process()])
        m.connected_empty(state) # v6 health has no authenticated field; connection-open is native evidence.
        for value in (False,'true',None):
            with self.assertRaises(m.MaintenanceError):m.connected_empty(dict(state,authenticated=value))
        m.connected_empty(dict(state,authenticated=True))
    def test_wrapper_cannot_execute_from_a_repo_or_tenant_image_path(self):
        with patch.object(m,'__file__','/tmp/untrusted-transport_update.py'):
            with self.assertRaises(m.MaintenanceError):m.operator_script()

    def test_transient_guardian_uses_external_wrapper_and_cleanup_even_on_kill(self):
        import json,tempfile,errno
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);socket_root=root/'socket-root';socket_root.mkdir()
            u=Mock();u.inspect.return_value={'Config':{'Image':'old-image'}}
            def systemd(argv):
                self.assertIn('--property=RuntimeMaxSec=180',argv)
                self.assertIn('--property=KillMode=control-group',argv)
                self.assertIn('--property=ExecStopPost=/usr/bin/python-test /operator/transport_update.py --tenant gustavo --cleanup '+argv[-1],argv)
                self.assertEqual(argv[-5:-1],['/operator/transport_update.py','--tenant','gustavo','--worker'])
                path=Path(argv[-1]);d=json.loads(path.read_text());d.update(success=True,cleanup_failures=[]);m.save(path,d)
                return Mock(returncode=0)
            with patch.object(m,'ROOT',root),patch.object(m,'SOCKET_ROOT',socket_root),patch.object(m,'updater',return_value=u),patch.object(m,'idle_work'),patch.object(m,'bridge_state',return_value={}),patch.object(m,'connected_empty'),patch.object(m,'credentials_metadata'),patch.object(m,'policy_snapshot',return_value={}),patch.object(m,'operator_script',return_value=Path('/operator/transport_update.py')),patch.object(m.os,'getxattr',side_effect=OSError(errno.ENODATA,'fixture'),create=True),patch.object(m.sys,'executable','/usr/bin/python-test'),patch.object(m.subprocess,'run',side_effect=systemd):
                m.launch(root/'source','a'*40)

    def test_unknown_or_noninteger_queue_never_allows_rollback(self):
        for value in (None,False,0.0,'0',-1,1):
            with patch.object(m,'idle_work'),patch.object(m,'bridge_state',return_value={'present':True,'queue':value,'processes':[]}),patch.object(m,'run') as run:
                self.assertFalse(m.rollback({'old_image':'old'},Mock()))
                run.assert_not_called()

    def test_fast_successful_updater_releases_drop_before_reconnect_checks(self):
        import json,tempfile
        profile=m.PROFILE
        self.addCleanup(m.use_profile,profile)
        m.use_profile(type(profile)('exemplo',22002,987,'172.31.241.0/24','fixture:example'))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'home').mkdir();(root/'home/gateway_state.json').write_text(json.dumps({'platforms':{'whatsapp':{'state':'connected'}}}))
            path=root/'journal.json';data=self.journal();data.update(label='doers-exemplo-maint-fixture',source='/fixture',commit='a'*40,policy={},target_image='new-image')
            u=Mock();u.inspect.return_value={'Config':{'Image':'new-image'},'State':{'Running':True}}
            child=Mock();child.poll.return_value=0;child.returncode=0
            state=dict(present=True,status='connected',own_session=True,queue=0,processes=[dict(self.process(),uid=22002)])
            with patch.object(m,'ROOT',root),patch.object(m,'read_journal',return_value=data),patch.object(m,'updater',return_value=u),patch.object(m,'idle_work'),patch.object(m,'bridge_state',return_value=state),patch.object(m,'credentials_metadata',return_value=[1,2,3,4]),patch.object(m,'policy_snapshot',return_value={}),patch.object(m,'close_transport'),patch.object(m,'run'),patch.object(m,'remove_network') as release,patch.object(m,'cleanup') as cleanup,patch.object(m.subprocess,'Popen',return_value=child) as child_process,patch.object(m.time,'sleep'):
                m.worker(path)
                self.assertEqual(child_process.call_args.args[0][-2:],['--tenant','exemplo'])
                release.assert_called_once_with(data['label'])
                self.assertTrue(data['network_released']);self.assertTrue(data['success'])
                cleanup.assert_called_once_with(path)


class PolicySourceTests(unittest.TestCase):
    def test_cron_window_flag_allows_future_schedule_but_refuses_running_work(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / 'home/cron').mkdir(parents=True)
            (root / 'home/gateway_state.json').write_text('{"pid": 42, "platforms": {}}')
            registry = root / 'home/cron/jobs.json'
            routine = dict(name='Resumo', enabled=True, next_run_at='2099-01-01T09:00:00+00:00')
            registry.write_text(json.dumps({'jobs': [routine]}))
            u = Mock()
            u.sqlite_counts.return_value = {}
            with patch.object(m, 'ROOT', root), patch.object(m, 'run', return_value='idle\n'):
                with self.assertRaisesRegex(m.MaintenanceError, 'cron_requires_separate_drain'):
                    m.idle_work(u)
                m.idle_work(u, allow_scheduled_cron_window=True)
                registry.write_text(json.dumps({'jobs': [dict(routine, state='running')]}))
                with self.assertRaisesRegex(m.MaintenanceError, 'cron_work_pending'):
                    m.idle_work(u, allow_scheduled_cron_window=True)

    def test_file_snapshot_reads_allow_all_from_env_and_never_calls_docker(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'config').mkdir()
            (root / 'home').mkdir()
            (root / 'config/runtime.env').write_text('WHATSAPP_ALLOW_ALL_USERS="false"\n')
            (root / 'home/config.yaml').write_text(json.dumps({'platforms': {'whatsapp': {
                'enabled': True, 'dm_policy': 'allowlist', 'group_policy': 'allowlist',
                'extra': {'allow_from': ['15550100001'], 'group_allow_from': ['12345678@g.us']},
            }}}))
            with patch.object(m, 'run') as run:
                result = m.policy_snapshot(allow_open_whatsapp=True, config_root=root)
            self.assertEqual(result, dict(enabled=True, dm_policy='allowlist', group_policy='allowlist',
                mode=None, allow_all_users=False, allow_from_count=1, allowed_users_count=0,
                group_allow_from_count=1, group_allowed_users_count=0))
            run.assert_not_called()

    def test_container_snapshot_uses_scoped_process_environment_without_exposing_values(self):
        data = dict(enabled=True, dm_policy='allowlist', group_policy='allowlist', mode='bot',
                    allow_all_users=True, allow_from_count=1, allowed_users_count=0,
                    group_allow_from_count=1, group_allowed_users_count=0)
        with patch.object(m, 'run', return_value=json.dumps(data)) as run:
            self.assertEqual(m.policy_snapshot(allow_open_whatsapp=True), data)
        command = run.call_args.args[0]
        self.assertEqual(command[:3], ['docker', 'exec', m.CONTAINER])
        self.assertIn("get_scoped_secret('WHATSAPP_ALLOW_ALL_USERS'", command[-1])
        compile(command[-1], '<policy-probe>', 'exec')
