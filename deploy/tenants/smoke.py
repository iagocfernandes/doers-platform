"""Read-only host verification using the same UID as the panel. No pairing or inference."""
import argparse
import json
from pathlib import Path
import socket
parser=argparse.ArgumentParser()
parser.add_argument('--organization-id',required=True)
parser.add_argument('--agent-id',required=True)
args=parser.parse_args()
ORG,AGENT=args.organization_id,args.agent_id
ACTOR='00000000-0000-4000-8000-000000000001'

def request(path,operation,**kwargs):
    body=dict(operation=operation,organization_id=ORG,agent_id=AGENT,**kwargs)
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(10);client.connect('/run/doers-gustavo/'+path)
        client.sendall(json.dumps(body).encode()+b'\n')
        data=b''
        while not data.endswith(b'\n'):
            part=client.recv(65536)
            assert part, 'Incomplete reply'
            data+=part
        result=json.loads(data)
    assert 'data' in result, (operation,result)
    return result['data']

profiles=request('control/broker.sock','profiles_list')
assert [(p['id'],p['name']) for p in profiles['profiles']]==[('default','Steve')]
print('control: default Steve only; profiles',len(profiles['profiles']))
office=request('office/broker.sock','office_list',actor_id=ACTOR)
print('office: reply keys',sorted(office))
integrations=request('integration/broker.sock','integration_status',actor_id=ACTOR,profile_id='default')
assert integrations['organization_id']==ORG and integrations['agent_id']==AGENT
assert integrations['integrations'][0]['state']=='disconnected'
assert all(item['state']!='connected' for item in integrations['integrations'])
assert not any(item.get('qr_data_url') for item in integrations['integrations'])
print('integrations:',[(row['id'],row['state']) for row in integrations['integrations']])
# The panel identity cannot read any tenant private home, config or data file.
for path in ('home/config.yaml','home/.env','config/runtime.env','state/office.sqlite'):
    try:Path('/srv/doers/tenants/gustavo',path).read_bytes()
    except PermissionError:pass
    else:raise AssertionError('Panel could read private tenant path: '+path)
print('panel filesystem isolation: verified')
