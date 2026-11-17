"""Offline native prompt proof. Use the selected runtime interpreter/PYTHONPATH.

Only a disposable /tmp home is used. No provider request or production home is
opened. Run against each supported Hermes snapshot, not the web app's Python.
"""
import json
import os
from pathlib import Path
import socket
import sys
import tempfile


def main():
    with tempfile.TemporaryDirectory(prefix='doers-behavior-fixture-', dir='/tmp') as temporary:
        fixture = Path(temporary).resolve()
        home, cwd, os_home = (fixture / name for name in ('hermes', 'unrelated-workspace', 'os-home'))
        for directory in (home, cwd, os_home):
            directory.mkdir(mode=0o700)
        os.environ['HOME'] = str(os_home)
        os.environ['HERMES_HOME'] = str(home)
        for name in list(os.environ):
            if name.endswith(('_KEY', '_TOKEN', '_SECRET', '_PASSWORD')) or name.startswith(
                    ('HERMES_PROFILE', 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'HERMES_EPHEMERAL_SYSTEM_PROMPT')):
                os.environ.pop(name, None)

        def audit(event, args):
            if event == 'open':
                path, mode, flags = args
                writing = ((isinstance(mode, str) and any(c in mode for c in 'wax+')) or
                           (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)))
                if writing and not isinstance(path, int):
                    target = Path(os.fsdecode(path)).resolve()
                    if target != fixture and fixture not in target.parents:
                        raise PermissionError('Fixture forbids writes outside temporary directory')
            elif event in ('subprocess.Popen', 'os.system', 'os.exec', 'os.spawn'):
                raise PermissionError('Fixture forbids subprocess execution')

        sys.addaudithook(audit)

        def no_connect(*_args, **_kwargs):
            raise OSError('Fixture forbids all sockets')

        socket.socket.connect = no_connect
        from backend.agent_behavior import (behavior_context_limit, behavior_prompt, default_soul,
                                            install_agent_behavior, persona_soul, runtime_soul)
        persona = default_soul()
        install_agent_behavior(home, soul=persona)
        (home / 'config.yaml').write_text(json.dumps(dict(
            model={'provider': 'openai', 'default': 'fixture-model'},
            context_file_max_chars=behavior_context_limit(),
            terminal={'backend': 'local', 'cwd': str(cwd)},
            mcp_servers={}, memory={'memory_enabled': False, 'user_profile_enabled': False})))
        assert not (cwd / 'AGENTS.md').exists()
        from run_agent import AIAgent
        from agent.prompt_builder import load_soul_md
        for platform in ('api_server', 'whatsapp'):
            agent = AIAgent(model='fixture-model', provider='openai', api_key='fixture-not-a-secret',
                            base_url='http://127.0.0.1:9/v1', enabled_toolsets=[],
                            disabled_toolsets=['all'], skip_memory=True, skip_background_review=True,
                            quiet_mode=True, cwd=str(cwd), platform=platform, load_soul_identity=True)
            prompt = agent._build_system_prompt(system_message='Fixture API instructions')
            assert behavior_prompt() in prompt, 'Complete rules must reach the actual native system prompt'
            assert 'Você é Steve.' in prompt
            assert 'em português por padrão' in prompt
            assert 'independentemente do canal' in prompt
            assert 'normal mode' in prompt and 'stop adhd mode' in prompt
            assert '### 10. No preamble' in prompt
            assert persona_soul((home / 'SOUL.md').read_text()) == persona
            print(f'{platform}: native system prompt includes Steve, PT and complete communication skill from unrelated cwd')
        maximum = 'a' * 12000
        (home / 'SOUL.md').write_text(runtime_soul(maximum))
        loaded = load_soul_md(context_length=4096, home_override=home)
        assert runtime_soul(maximum).strip() == loaded, 'No truncation of the full skill or maximum persona'
        print('native identity slot: complete baseline + 12k persona, no truncation; no inference or external sockets')


if __name__ == '__main__':
    main()
