"""Connect the running Fazenda gateway to the Doers control socket."""
from pathlib import Path
import sys

def patch_gateway(source):
    def replace(before, after):
        nonlocal source
        if source.count(before) != 1:
            raise ValueError('Unexpected Fazenda gateway source: ' + before.splitlines()[0])
        source = source.replace(before, after, 1)

    replace('DB_LOCK=threading.RLock()\n',
            'DB_LOCK=threading.RLock()\nDOERS_CONTROL_SOCKET=os.environ.get("DOERS_CONTROL_SOCKET", "")\n')
    replace('def provider_status():\n',
            '''def provider_status():
 if DOERS_CONTROL_SOCKET:
  from fazenda_control.provider import provider_status as doers_provider_status
  status=doers_provider_status()
  try:
   marker=json.loads((ROOT/'inference-verified.json').read_text())
   status['inference_verified']=(status['state']=='configured_unverified'
                                and marker.get('provider')==status['provider'] and marker.get('model')==status['model'])
  except (OSError,ValueError,AttributeError):
   pass
  return status
''')
    replace("'context':ctx,**provider_config(),'channel':channel,",
            "'context':ctx,'provider':p['provider'],'model':p['model'],'channel':channel,")
    replace("json.dumps({'at':time.time(),'agent_id':agent})",
            "json.dumps({'at':time.time(),'agent_id':agent,'provider':p['provider'],'model':p['model']})")
    replace("'conversation_test':{'state':'verified' if (ROOT/'inference-verified.json').exists() else 'not_verified'}",
            "'conversation_test':{'state':'verified' if provider_status()['inference_verified'] else 'not_verified'}")
    replace("   elif route.startswith('/channels/whatsapp'):\n    if actor['role']!='admin':raise Fault('FORBIDDEN',403)\n",
            """   elif route.startswith('/channels/whatsapp'):
    if actor['role']!='admin':raise Fault('FORBIDDEN',403)
    if DOERS_CONTROL_SOCKET:raise Fault('MANAGEMENT_MOVED_TO_DOERS',409)
""")
    replace("   elif route=='/provider/model' and post:\n    if actor['role']!='admin':raise Fault('FORBIDDEN',403)\n",
            """   elif route=='/provider/model' and post:
    if actor['role']!='admin':raise Fault('FORBIDDEN',403)
    if DOERS_CONTROL_SOCKET:raise Fault('MANAGEMENT_MOVED_TO_DOERS',409)
""")
    replace(' database().close();CHANNEL=WhatsApp(inbound)\n',
            ''' database().close();CHANNEL=WhatsApp(inbound)
 if DOERS_CONTROL_SOCKET:
  from fazenda_control.channel import serve as serve_doers_channel
  threading.Thread(target=serve_doers_channel,args=(CHANNEL,DOERS_CONTROL_SOCKET),kwargs={
   'organization_id':os.environ['DOERS_ORGANIZATION_ID'],'agent_id':os.environ['DOERS_AGENT_ID'],
  },name='doers-channel-control',daemon=True).start()
''')
    return source

if __name__ == '__main__':
    original, target = map(Path, sys.argv[1:])
    rendered = patch_gateway(original.read_text())
    compile(rendered, str(target), 'exec')
    target.write_text(rendered)
