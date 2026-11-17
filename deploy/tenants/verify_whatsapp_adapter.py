"""Read-only image smoke, with a disposable own-home fixture and network disabled."""
import json
import os
import subprocess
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
        os.environ['WHATSAPP_MODE']='bot'
        adapter=WhatsAppAdapter(PlatformConfig(enabled=True,extra={
            'session_path':str(session),'bridge_port':3000,'dm_policy':'open','group_policy':'open',
            'allow_from':['*'],'require_mention':True}))
        assert adapter._preflight(), 'Native WhatsApp adapter prerequisites unavailable'
        assert adapter._bridge_process is None
        assert adapter._bridge_env()['WHATSAPP_ALLOWED_USERS']=='*'
        assert adapter._bridge_env()['WHATSAPP_MODE']=='bot'
        dm=dict(chatId='fixture@lid',senderId='fixture@lid',body='fixture',isGroup=False)
        group=dict(chatId='fixture@g.us',senderId='fixture@lid',body='fixture',isGroup=True,
                   botIds=['fixture-bot@lid'])
        # Wildcard opens only the Node bridge; native intake requires an independent opt-in.
        os.environ.pop('WHATSAPP_ALLOW_ALL_USERS',None)
        os.environ.pop('GATEWAY_ALLOW_ALL_USERS',None)
        assert not adapter._should_process_message(dm)
        os.environ['WHATSAPP_ALLOW_ALL_USERS']='true'
        assert adapter._should_process_message(dm)
        assert not adapter._should_process_message(group)
        assert adapter._should_process_message(dict(group,mentionedIds=['fixture-bot@lid']))
        assert adapter._should_process_message(dict(group,quotedParticipant='fixture-bot@lid'))
        assert not adapter._should_process_message(dict(group,body='Steve, fixture'))
        # Pure bridge helpers only: no Baileys/socket/session/network initialization.
        subprocess.run(['/opt/tools/node/bin/node','--input-type=module','-e', '''
import assert from 'node:assert/strict';
import {matchesAllowedSender,matchesInboundWhatsAppGroup,parseAllowedUsers} from 'file:///opt/hermes/scripts/whatsapp-bridge/allowlist.js';
import {classifyOwnerMessageGate} from 'file:///opt/hermes/scripts/whatsapp-bridge/owner_message_gate.js';
const fixture='/tmp/doers-nonexistent-whatsapp-fixture';
assert.equal(matchesAllowedSender('fixture@lid','',parseAllowedUsers(''),fixture),false);
assert.equal(matchesAllowedSender('fixture@lid','',parseAllowedUsers('*'),fixture),true);
assert.equal(matchesInboundWhatsAppGroup({chatId:'fixture@g.us',groupPolicy:'open',groupAllowedUsers:new Set(),sessionDir:fixture}),true);
assert.equal(classifyOwnerMessageGate({fromMe:true,fromOwnerEnabled:true,messageId:'fixture',chatId:'fixture@lid',allowlistMatches:()=>true}).action,'forward_owner');
'''],check=True,capture_output=True)
        print('native_open_bot_dm_group_mention_contract true')
        print('native_node_selected_own_image_path true')
        print('native_whatsapp_requirements true')
        print('native_whatsapp_adapter_preflight true')
        print('network_pairing_inference_messages_exercised false')

if __name__=='__main__':main()
