"""Native compatibility check confined to a freshly generated /tmp fixture.

Run with Hermes' selected interpreter/site-packages and source on PYTHONPATH.
No production home is opened, no inference is invoked, and outbound sockets are denied.
"""
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
from unittest.mock import patch
from uuid import uuid4


def assert_environment_unchanged(expected):
    current = dict(os.environ)
    changed = sorted(name for name in set(current) | set(expected)
                     if current.get(name) != expected.get(name))
    # Never include environment values in a failure, even in this fixture.
    assert current == expected, 'Environment keys changed: ' + ', '.join(changed)


def main():
    with tempfile.TemporaryDirectory(prefix='doers-profile-fixture-', dir='/tmp') as temporary:
        fixture = Path(temporary).resolve()
        home = fixture / 'hermes'
        home.mkdir(mode=0o700)
        os_home = fixture / 'os-home'
        os_home.mkdir(mode=0o700)
        # Only this isolated fixture process: never mutate a gateway/broker's environment.
        os.environ['HOME'] = str(os_home)
        os.environ['HERMES_HOME'] = str(home)
        for name in list(os.environ):
            if name.endswith(('_KEY', '_TOKEN', '_SECRET', '_PASSWORD')) or name.startswith(('HERMES_PROFILE', 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY')):
                os.environ.pop(name, None)
        # Hermes 1.0 looks for the temporary directory while importing.
        tempfile.tempdir = str(fixture)
        # Deny writes outside the temporary fixture even if native code regresses.
        def checked(path, directory_fd=None):
            if isinstance(path, int):
                return
            value = os.fsdecode(path)
            base = Path(os.readlink(f'/proc/self/fd/{directory_fd}')) if isinstance(directory_fd, int) and directory_fd >= 0 else Path.cwd()
            target = (base / value).resolve()
            if target != fixture and fixture not in target.parents:
                raise PermissionError('Fixture forbids writes outside temporary directory')

        def audit(event, args):
            if event == 'open':
                path, mode, flags = args
                if (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
                    checked(path)
            elif event in ('os.remove', 'os.rmdir', 'os.mkdir', 'os.chmod', 'os.chown', 'os.utime'):
                checked(args[0], args[-1] if len(args) > 1 and isinstance(args[-1], int) else None)
            elif event in ('os.rename', 'os.replace'):
                checked(args[0], args[2] if len(args) > 2 else None)
                checked(args[1], args[3] if len(args) > 3 else None)
            elif event in ('subprocess.Popen', 'os.system', 'os.exec', 'os.spawn'):
                raise PermissionError('Fixture forbids subprocess execution')
        sys.addaudithook(audit)
        original_connect = socket.socket.connect

        def fixture_only_connect(stream, address):
            if isinstance(address, str) and address.startswith(str(fixture) + '/'):
                return original_connect(stream, address)
            raise OSError('Fixture forbids external sockets')

        socket.socket.connect = fixture_only_connect
        (home / 'config.yaml').write_text('model:\n  provider: openai\n  default: fixture-model\n')
        (home / '.env').write_text('')
        (home / '.env').chmod(0o600)
        (home / 'SOUL.md').write_text('Fixture Steve')

        from backend.agent_profiles import BASIC_TOOLSETS, AgentProfiles, NativeAgentProfiles
        from backend.operations import BrokerError
        native = NativeAgentProfiles(home)
        with native.scope('default'):
            candidate = native._policy(native.config('default'), {})
            from hermes_cli.tools_config import _get_platform_tools
            basic = set(BASIC_TOOLSETS)
            assert _get_platform_tools(candidate, 'api_server') == basic
            from model_tools import get_tool_definitions
            offered = {tool['function']['name'] for tool in get_tool_definitions(enabled_toolsets=sorted(basic), quiet_mode=True)}
            assert {'memory', 'skill_view', 'skill_manage'} <= offered
            assert not offered & {'terminal', 'read_file', 'write_file', 'patch', 'search_files', 'execute_code',
                                  'browser_exec', 'delegate_task', 'session_search', 'cronjob'}
            for muted in (['web'], "['web']"):  # `hermes config set` stores the list as text.
                quiet = native._policy({**native.config('default'), 'agent': {'disabled_toolsets': muted}}, {})
                assert _get_platform_tools(quiet, 'api_server') == basic - {'web'}
            imported = native._policy(native.config('default'), {'fixture-mcp': {'url': 'https://example.invalid/mcp'}})
            assert _get_platform_tools(imported, 'api_server') == basic | {'fixture-mcp'}

        manager = AgentProfiles(home, fixture / 'profiles.sqlite',
                                profiles=[dict(id='default', name='Steve', role='Direção', department='Direção')], native=native)
        actor = '00000000-0000-0000-0000-000000000001'
        # create_profile's lazy service-manager detection imports this module.
        # Its process bootstrap adds tool directories to PATH once; initialize
        # it in this isolated home before measuring profile-scope restoration.
        # PATH remains part of every full environment equality assertion below.
        import hermes_cli.gateway
        from agent.i18n import get_language, t
        get_language();t('gateway.progress.status_fallback_short')
        before_environment = dict(os.environ)
        request = dict(name='Fixture Agent', role='Fixture', department='Fixture', soul='Own fixture SOUL',
                       revision=manager.list()['revision'], idempotency_key=str(uuid4()))
        original_apply = native.apply

        def interrupt_after_policy(*args, **kwargs):
            original_apply(*args, **kwargs)
            raise RuntimeError('Fixture interrupted after native policy write')

        with patch.object(native, 'apply', side_effect=interrupt_after_policy):
            try:
                manager.create(request, actor)
                raise AssertionError('Fixture interruption was not exercised')
            except BrokerError as exc:
                assert exc.code == 'profile_unavailable'
        pending = dict(manager.db.execute('SELECT * FROM agent_profile_commands').fetchone())
        assert pending['status'] == 'pending' and pending['profile'] not in manager.ids()
        assert native.path(pending['profile']).is_dir()
        created = manager.create(request, actor)
        assert created['id'] == pending['profile']
        assert len(list((home / 'profiles').glob('agent-*'))) == 1
        assert manager.create(request, actor)['id'] == created['id']
        assert created['managed'] and created['soul'] == 'Own fixture SOUL'
        from backend.agent_behavior import behavior_prompt, behavior_context_limit, persona_soul
        native_soul = (native.path(created['id']) / 'SOUL.md').read_text()
        assert behavior_prompt() in native_soul
        assert persona_soul(native_soul) == request['soul']
        assert (native.path(created['id']) / 'AGENTS.md').is_file()
        assert (native.path(created['id']) / 'skills/i-have-adhd/SKILL.md').is_file()
        assert (native.path(created['id']) / 'locales/pt.yaml').is_file()
        assert (native.path(created['id']) / 'status_phrases.yaml').is_file()
        private = manager.private_keys()
        assert set(private) == {created['id']} and len(private[created['id']]) >= 32
        with native.scope(created['id']):
            from hermes_cli.config import load_config
            from agent.i18n import get_language, t
            assert load_config()['display']['language']=='pt'
            assert get_language()=='pt'
            messages=json.loads((native.path(created['id'])/'locales/pt.yaml').read_text())
            assert t('gateway.notify.no_home_channel')==messages['gateway.notify.no_home_channel']
            cfg = load_config()
            assert _get_platform_tools(cfg, 'api_server') == basic
            assert cfg.get('mcp_servers', {}) == {}
            assert cfg['context_file_max_chars'] >= behavior_context_limit()
        assert str(home) not in json.dumps(manager.list())
        assert private[created['id']] not in json.dumps(manager.list())
        assert (home / 'SOUL.md').read_text() == 'Fixture Steve'
        assert_environment_unchanged(before_environment)
        # A native connector in the default home cannot be selected in another profile.
        with native.scope('default'):
            from hermes_cli.config import atomic_config_replace, get_config_path, save_env_value_secure
            cfg = native.config('default')
            cfg['mcp_servers'] = {'fixture-mcp': {'url': 'https://example.invalid/mcp',
                                  'headers': {'Authorization': 'Bearer ${FIXTURE_MCP_TOKEN}'}}}
            atomic_config_replace(get_config_path(), cfg)
            save_env_value_secure('FIXTURE_MCP_TOKEN', 'fixture-token')
        from backend.broker import BrokerError
        try:
            manager.patch(created['id'], dict(integrations=[dict(source_profile_id='default', server_name='fixture-mcp')],
                          revision=manager.get(created['id'])['revision'], idempotency_key=str(uuid4())), actor)
        except BrokerError as error:
            assert error.code == 'integration_authorization_required'
        else:
            raise AssertionError('Accepted a connection belonging to another profile')
        from agent.secret_scope import load_env_file
        assert not any(key.startswith('DOERS_MCP_') for key in load_env_file(native.path(created['id']) / '.env'))
        assert native.config(created['id']).get('mcp_servers', {}) == {}
        assert_environment_unchanged(before_environment)
        with native.scope(created['id']):
            cfg=native.config(created['id'])
            cfg['display']['language']='en'  # A later explicit preference must survive persona edits.
            atomic_config_replace(get_config_path(),cfg)
        manager.patch(created['id'], dict(name='Renamed Fixture', soul='Updated fixture SOUL',
                       revision=manager.get(created['id'])['revision'], idempotency_key=str(uuid4())), actor)
        assert manager.get(created['id'])['soul'] == 'Updated fixture SOUL'
        edited_native_soul = (native.path(created['id']) / 'SOUL.md').read_text()
        assert behavior_prompt() in edited_native_soul
        assert persona_soul(edited_native_soul) == 'Updated fixture SOUL'
        assert native.config(created['id'])['display']['language']=='en'
        # Exercise the exact broker and native helpers on two independent stores.
        from backend.broker import ControlBroker
        child = created['id']
        child_home = native.path(child)
        org, agent = str(uuid4()), str(uuid4())
        job = {'id': 'same-job', 'name': 'Same fixture job', 'enabled': True,
               'state': 'scheduled', 'schedule': {'kind': 'cron', 'expr': '0 8 * * *'},
               'prompt': 'Fixture only', 'timezone': 'UTC'}
        for target in (home, child_home):
            (target / 'cron').mkdir(exist_ok=True)
            (target / 'cron/jobs.json').write_text(json.dumps({'jobs': [job]}))
            (target / 'memories').mkdir(exist_ok=True)
            (target / 'memories/MEMORY.md').write_text('Identical fixture note')
        broker = ControlBroker([dict(organization_id=org, agent_id=agent, hermes_home=str(home),
                                      office_profiles=[dict(id='default', name='Steve', role='Direção', department='Direção')])],
                               fixture / 'audit.sqlite')
        broker.profile_managers[(org, agent)] = manager
        root_cron = (home / 'cron/jobs.json').read_bytes()
        root_memory = (home / 'memories/MEMORY.md').read_bytes()
        routine = broker.request('snapshot', org, agent, profile_id=child)['routines'][0]
        broker.request('mutate', org, agent, profile_id=child, job_id='same-job', actor_id=actor,
                       change={'name': 'Child fixture job', 'revision': routine['revision'], 'idempotency_key': str(uuid4())})
        assert broker.request('snapshot', org, agent, profile_id=child)['routines'][0]['name'] == 'Child fixture job'
        assert (home / 'cron/jobs.json').read_bytes() == root_cron
        entry = broker.request('memory', org, agent, profile_id=child)['entries'][0]
        assert broker.request('memory', org, agent, profile_id='default')['entries'][0]['id'] == entry['id']
        broker.request('memory_mutate', org, agent, profile_id=child, node_id=entry['id'], actor_id=actor,
                       change={'text': 'Child fixture note', 'revision': entry['id'], 'idempotency_key': str(uuid4())})
        assert broker.request('memory', org, agent, profile_id=child)['entries'][0]['text'] == 'Child fixture note'
        assert (home / 'memories/MEMORY.md').read_bytes() == root_memory
        assert_environment_unchanged(before_environment)
        broker.audit.close()
        manager.db.close()
        print(json.dumps(dict(native_cron_isolation=True, native_memory_isolation=True, status='passed', native_create=True, soul_write=True, api_toolsets_restricted=True,
                              connector_allowlist=True, private_keys_hidden=True, production_home_opened=False,
                              inference=False, external_sockets=False)))


if __name__ == '__main__':
    main()
