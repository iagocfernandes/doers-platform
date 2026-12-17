"""Read-only host verification using the same UID as the panel. No pairing or inference."""
import argparse
import json
import socket

if __package__:
    from .tenant_profile import add_tenant_argument, load_profile
else:
    from tenant_profile import add_tenant_argument, load_profile

parser=argparse.ArgumentParser()
add_tenant_argument(parser)
parser.add_argument('--organization-id',required=True)
parser.add_argument('--agent-id',required=True)
parser.add_argument('--agent-name',default='Steve')
parser.add_argument('--migrated-steve', action='store_true',
                    help='Require the existing Doers WhatsApp session instead of a fresh tenant')
args=parser.parse_args()
if args.migrated_steve and args.tenant != 'doers':
    parser.error('--migrated-steve requires --tenant doers')
try:
    profile=load_profile(args.tenant)
except ValueError as error:
    parser.error(str(error))
ORG,AGENT=args.organization_id,args.agent_id
ACTOR='00000000-0000-4000-8000-000000000001'

def request(path,operation,**kwargs):
    body=dict(operation=operation,organization_id=ORG,agent_id=AGENT,**kwargs)
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(10);client.connect(str(profile.run_dir/path))
        client.sendall(json.dumps(body).encode()+b'\n')
        data=b''
        while not data.endswith(b'\n'):
            part=client.recv(65536)
            assert part, 'Incomplete reply'
            data+=part
        result=json.loads(data)
    assert 'data' in result, operation
    return result['data']

profiles=request('control/broker.sock','profiles_list')
assert [(p['id'],p['name']) for p in profiles['profiles']]==[('default',args.agent_name)]
print(f'control: default {args.agent_name} only; profiles',len(profiles['profiles']))
office=request('office/broker.sock','office_list',actor_id=ACTOR)
print('office: reply keys',sorted(office))
integrations=request('integration/broker.sock','integration_status',actor_id=ACTOR,profile_id='default')
assert integrations['organization_id']==ORG and integrations['agent_id']==AGENT
assert integrations['profile_id'] == 'default'
if args.migrated_steve:
    whatsapp = [item for item in integrations['integrations'] if item['id'] == 'whatsapp']
    assert len(whatsapp) == 1 and whatsapp[0]['state'] == 'connected', 'Steve WhatsApp not connected'
else:
    assert integrations['integrations'][0]['state']=='disconnected'
    assert all(item['state']!='connected' for item in integrations['integrations'])
assert not any(item.get('qr_data_url') for item in integrations['integrations'])
print('integrations:',[(row['id'],row['state']) for row in integrations['integrations']])
# The panel identity cannot read any tenant private home, config or data file.
for path in ('home/config.yaml','home/.env','config/runtime.env','state/office.sqlite'):
    try:(profile.root/path).open('rb').close()
    except PermissionError:pass
    else:raise AssertionError('Panel could read private tenant path: '+path)
print('panel filesystem isolation: verified')
