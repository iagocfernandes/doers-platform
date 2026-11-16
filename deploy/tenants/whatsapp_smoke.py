"""Explicit owner-authorized fresh QR smoke. Never print/store QR or scan/send messages."""
import base64
from datetime import datetime, timezone
import argparse
import json
import socket
import time
from uuid import uuid4
parser=argparse.ArgumentParser()
parser.add_argument('--organization-id',required=True)
parser.add_argument('--agent-id',required=True)
args=parser.parse_args()
ORG,AGENT=args.organization_id,args.agent_id
ACTOR='00000000-0000-4000-8000-000000000001'
def request(operation):
    body=dict(operation=operation,organization_id=ORG,agent_id=AGENT,profile_id='default',actor_id=ACTOR)
    if operation!='integration_status':body['idempotency_key']=str(uuid4())
    with socket.socket(socket.AF_UNIX) as stream:
        stream.settimeout(12);stream.connect('/run/doers-gustavo/integration/broker.sock')
        stream.sendall(json.dumps(body).encode()+b'\n');raw=b''
        while not raw.endswith(b'\n'):
            chunk=stream.recv(65536)
            assert chunk,'Incomplete reply'
            raw+=chunk
        data=json.loads(raw)
    assert 'data' in data, data.get('error',{}).get('code')
    return next(row for row in data['data']['integrations'] if row['id']=='whatsapp')
start=time.time();evidence={}
try:
    initial=request('integration_status');assert initial['state']=='disconnected'
    request('whatsapp_connect')
    deadline=time.time()+45
    while time.time()<deadline:
        row=request('integration_status')
        if row['state']=='qr_pending':
            image=base64.b64decode(row['qr_data_url'].split(',',1)[1],validate=True)
            assert image.startswith(b'\x89PNG\r\n\x1a\n')
            expires=datetime.fromisoformat(row['expires_at'])
            assert 0<(expires-datetime.now(timezone.utc)).total_seconds()<60
            evidence.update(qr_generated=True,png_valid=True,expiry_future=True,connected=False,elapsed_seconds=round(time.time()-start,2))
            del image,row
            break
        if row['state']=='error':raise AssertionError('pairing failed: '+row.get('reason_code','unknown'))
        time.sleep(1)
    else:raise AssertionError('QR not generated within 45 seconds')
finally:
    row=request('whatsapp_disconnect')
    evidence.update(disconnected=row['state']=='disconnected',qr_cleared=row['qr_data_url'] is None)
    assert evidence['disconnected'] and evidence['qr_cleared']
print(json.dumps(evidence,sort_keys=True))
