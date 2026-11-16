"""Read-only image smoke, with a disposable own-home fixture and network disabled."""
import json
import os
from pathlib import Path
import tempfile


def main():
    with tempfile.TemporaryDirectory(prefix='doers-adapter-') as directory:
        home=Path(directory)/'home';home.mkdir(mode=0o700)
        os.environ['HERMES_HOME']=str(home)
        from hermes_constants import find_node_executable
        from plugins.platforms.whatsapp.adapter import WhatsAppAdapter,check_whatsapp_requirements
        from gateway.config import PlatformConfig
        from pm.lock import Facts,Lockfile
        from pm.store import current_target,tree_digest
        source=Path('/opt/hermes');store=Path('/opt/tools')
        assert find_node_executable('node')=='/opt/tools/node/bin/node'
        fact=Facts(store/'facts.json',strict=True).get('node')
        assert fact['entry']=='node' and fact['target']==current_target()
        assert fact['version']==Lockfile(source/'pm/lock.json').version('node')
        assert len(fact['digest'])==64 and fact['artifacts']
        assert tree_digest(store/'node')==fact['digest']
        assert '/srv/doers/' not in json.dumps(fact)
        assert check_whatsapp_requirements()
        session=home/'whatsapp/session';session.mkdir(parents=True,mode=0o700)
        (session/'creds.json').write_text('{}')  # existence fixture only; never connect or authenticate.
        adapter=WhatsAppAdapter(PlatformConfig(enabled=True,extra={
            'session_path':str(session),'bridge_port':3000,'dm_policy':'pairing','group_policy':'disabled'}))
        assert adapter._preflight(), 'Native WhatsApp adapter prerequisites unavailable'
        assert adapter._bridge_process is None
        print('native_node_selected_own_image_path true')
        print('native_whatsapp_requirements true')
        print('native_whatsapp_adapter_preflight true')
        print('network_pairing_inference_messages_exercised false')

if __name__=='__main__':main()
