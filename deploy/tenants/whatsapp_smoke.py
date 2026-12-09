"""Explicit owner-authorized fresh QR smoke. Never print/store QR or scan/send messages."""
import base64
from datetime import datetime, timezone
import argparse
import json
import socket
import time
from uuid import uuid4

if __package__:
    from .tenant_profile import add_tenant_argument, load_profile
else:
    from tenant_profile import add_tenant_argument, load_profile

ACTOR='00000000-0000-4000-8000-000000000001'

def integration_request(socket_path, organization_id, agent_id, operation):
    body=dict(operation=operation,organization_id=organization_id,agent_id=agent_id,profile_id='default',actor_id=ACTOR)
    if operation!='integration_status':body['idempotency_key']=str(uuid4())
    with socket.socket(socket.AF_UNIX) as stream:
        stream.settimeout(12);stream.connect(str(socket_path))
        stream.sendall(json.dumps(body).encode()+b'\n');raw=b''
        while not raw.endswith(b'\n'):
            chunk=stream.recv(65536)
            assert chunk,'Incomplete reply'
            raw+=chunk
        data=json.loads(raw)
    assert 'data' in data, data.get('error',{}).get('code')
    return next(row for row in data['data']['integrations'] if row['id']=='whatsapp')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    add_tenant_argument(parser)
    parser.add_argument('--organization-id',required=True)
    parser.add_argument('--agent-id',required=True)
    args=parser.parse_args()
    try:
        profile=load_profile(args.tenant)
    except ValueError as error:
        parser.error(str(error))
    socket_path=profile.run_dir/'integration/broker.sock'

    def request(operation):
        return integration_request(socket_path,args.organization_id,args.agent_id,operation)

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


if __name__=='__main__':
    main()
