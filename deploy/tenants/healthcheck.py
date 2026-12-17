import http.client
import os
import json
import socket
from pathlib import Path
for path in ('control/broker.sock','office/broker.sock','office/connected-tools.sock','provider/provider.sock','integration/broker.sock'):
    assert (Path('/tenant/sockets')/path).is_socket(), path
conn=http.client.HTTPConnection('127.0.0.1',8642,timeout=3)
conn.request('GET','/p/default/v1/toolsets',headers={'Authorization':'Bearer '+os.environ['API_SERVER_KEY']})
response=conn.getresponse()
assert response.status==200, response.status
response.read()
if os.environ.get('DOERS_WHATSAPP_ACCESS_MANAGED') == '1':
    for path in ('integration/access.sock','access/gateway.sock'):
        assert (Path('/tenant/sockets')/path).is_socket(), 'access_socket_missing'
    with socket.socket(socket.AF_UNIX) as stream:
        stream.settimeout(3)
        stream.connect('/tenant/sockets/access/gateway.sock')
        stream.sendall(b'{"operation":"whatsapp_health"}\n')
        raw = b''
        while not raw.endswith(b'\n'):
            piece=stream.recv(4096)
            assert piece and len(raw)<8192, 'access_health_invalid'
            raw+=piece
        data=json.loads(raw).get('data',{})
        assert data.get('managed') is True and data.get('ready') is True, 'access_boundary_not_ready'
